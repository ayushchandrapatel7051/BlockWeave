"""
Neo4j graph persistence for traced transaction graphs.

Stores the FULL transaction graph explored during an analysis (not just the
attribution path): wallets, contracts, VASP entities and transfer edges.

All writes are additive MERGEs — existing Neo4j data is never deleted.
"""
from typing import Any, Dict, List, Optional, Set
import threading

from neo4j import GraphDatabase
from src.utils.config import settings
from src.utils.logger import logger

# How deep the read-side BFS goes when retrieving a graph from Neo4j
MAX_READ_DEPTH = 6


class Neo4jGraphStore:
    """Persists and retrieves transaction graphs in Neo4j.

    Checks connectivity once per process with a short timeout (<= 2s) and
    caches the result so an offline Neo4j instance never slows down requests
    with repeated connection retries.
    """

    _instance: Optional["Neo4jGraphStore"] = None

    def __init__(self):
        self._driver = None
        self._database: Optional[str] = None
        self._available: Optional[bool] = None
        self._availability_checked: bool = False
        self._unavailable_logged: bool = False
        self._lock = threading.Lock()

    @classmethod
    def instance(cls) -> "Neo4jGraphStore":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def reset_connectivity_cache(self) -> None:
        """Reset cached connectivity state (intended for tests)."""
        with self._lock:
            self._available = None
            self._availability_checked = False
            self._unavailable_logged = False
            self._database = None
            if self._driver is not None:
                try:
                    self._driver.close()
                except Exception:
                    pass
                self._driver = None

    def _connect_timeout(self) -> float:
        raw = getattr(settings, "NEO4J_CONNECT_TIMEOUT_SECONDS", 1.5)
        return max(0.1, min(float(raw), 2.0))

    def _get_driver(self):
        if self._driver is None:
            timeout = self._connect_timeout()
            self._driver = GraphDatabase.driver(
                settings.NEO4J_URI,
                auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD),
                connection_timeout=timeout,
                connection_acquisition_timeout=timeout,
                max_transaction_retry_time=timeout,
            )
        return self._driver

    def is_available(self) -> bool:
        """Check Neo4j connectivity once per process (<= 2s timeout) and cache."""
        if self._availability_checked:
            return bool(self._available)

        with self._lock:
            if self._availability_checked:
                return bool(self._available)
            try:
                driver = self._get_driver()
                driver.verify_connectivity()
                # Resolve usable database name once while connected
                self._resolve_database_locked(driver)
                self._available = True
            except Exception as exc:
                self._available = False
                if self._driver is not None:
                    try:
                        self._driver.close()
                    except Exception:
                        pass
                    self._driver = None
                if not self._unavailable_logged:
                    logger.warning(
                        f"Neo4j unavailable at {settings.NEO4J_URI} ({exc}); "
                        "skipping graph enrichment for this process"
                    )
                    self._unavailable_logged = True
            finally:
                self._availability_checked = True
            return bool(self._available)

    def _resolve_database_locked(self, driver) -> str:
        """Resolve usable database name once (Community Edition only ships 'neo4j')."""
        if self._database is None:
            candidates = [settings.NEO4J_DATABASE, "neo4j"]
            for db in candidates:
                try:
                    with driver.session(database=db) as session:
                        session.run("RETURN 1").single()
                    self._database = db
                    break
                except Exception as e:
                    logger.debug(f"Neo4j database '{db}' not usable: {e}")
            if self._database is None:
                self._database = "neo4j"
        return self._database

    def _get_database(self) -> str:
        if self._database is None:
            return self._resolve_database_locked(self._get_driver())
        return self._database

    def _session(self):
        return self._get_driver().session(database=self._get_database())

    def healthy(self) -> bool:
        return self.is_available()

    # ------------------------------------------------------------------
    # Write path
    # ------------------------------------------------------------------
    def save_graph(
        self,
        root_address: str,
        chain: str,
        graph: Dict[str, Any],
    ) -> bool:
        """
        Persist an explored graph. Additive only (MERGE) — no deletes.

        graph format (as produced by AttributionService):
            {
              "nodes": [{"address","type","depth","vasp_name",...}, ...],
              "edges": [{"tx_hash","source","target","value",...}, ...],
              "attribution_path": [addr, ...]  (optional)
            }
        """
        nodes: List[Dict[str, Any]] = graph.get("nodes") or []
        edges: List[Dict[str, Any]] = graph.get("edges") or []
        attribution_path = graph.get("attribution_path") or []

        if not nodes or not self.is_available():
            return False

        try:
            with self._session() as session:
                session.execute_write(
                    self._tx_save_nodes, root_address, chain, nodes, attribution_path
                )
                if edges:
                    session.execute_write(self._tx_save_edges, chain, edges)
            logger.info(
                f"Saved graph to Neo4j: root={root_address} chain={chain} "
                f"nodes={len(nodes)} edges={len(edges)}"
            )
            return True
        except Exception as e:
            logger.warning(f"Failed to save graph to Neo4j: {e}")
            return False

    @staticmethod
    def _tx_save_nodes(tx, root_address: str, chain: str, nodes: list, attribution_path: list):
        path_set = {a.lower() for a in attribution_path}
        for node in nodes:
            address = (node.get("address") or "").lower()
            if not address:
                continue
            depth = node.get("depth", 1)
            node_type = node.get("type", "wallet")
            is_root = node_type == "root" or address == root_address.lower()
            label = "Contract" if node_type == "contract" else "Wallet"

            tx.run(
                f"""
                MERGE (n:{label} {{address: $address, chain: $chain}})
                SET n.depth = CASE WHEN n.depth IS NULL OR $depth < n.depth
                                   THEN $depth ELSE n.depth END,
                    n.is_root = coalesce(n.is_root, false) OR $is_root,
                    n.on_attribution_path = coalesce(n.on_attribution_path, false) OR $on_path
                """,
                address=address,
                chain=chain,
                depth=depth,
                is_root=is_root,
                on_path=address in path_set,
            )

            # VASP entity node linked to the wallet address it controls
            vasp_name = node.get("vasp_name")
            if vasp_name:
                tx.run(
                    """
                    MATCH (n {address: $address, chain: $chain})
                    MERGE (v:VASP {name: $name, chain: $chain})
                    MERGE (v)-[:HAS_ADDRESS]->(n)
                    """,
                    address=address,
                    chain=chain,
                    name=vasp_name,
                )

    @staticmethod
    def _tx_save_edges(tx, chain: str, edges: list):
        for edge in edges:
            source = (edge.get("source") or "").lower()
            target = (edge.get("target") or "").lower()
            if not source or not target:
                continue
            edge_id = f"{edge.get('tx_hash')}:{source}:{target}"
            tx.run(
                """
                MERGE (a {address: $source, chain: $chain})
                MERGE (b {address: $target, chain: $chain})
                MERGE (a)-[t:TRANSFERRED {edge_id: $edge_id}]->(b)
                SET t.tx_hash = $tx_hash,
                    t.value = $value,
                    t.timestamp = $timestamp,
                    t.block_number = $block_number,
                    t.fee = $fee,
                    t.status = $status,
                    t.asset = $asset,
                    t.chain = $chain
                """,
                source=source,
                target=target,
                chain=chain,
                edge_id=edge_id,
                tx_hash=edge.get("tx_hash"),
                value=edge.get("value", 0.0),
                timestamp=edge.get("timestamp"),
                block_number=edge.get("block_number"),
                fee=edge.get("fee", 0.0),
                status=edge.get("status"),
                asset=edge.get("asset"),
            )

    # ------------------------------------------------------------------
    # Read path — BFS from the root wallet using Cypher
    # ------------------------------------------------------------------
    def get_graph(self, root_address: str, chain: str) -> Optional[Dict[str, Any]]:
        """Retrieve the stored graph for a root wallet via Cypher BFS."""
        if not self.is_available():
            return None
        root = root_address.lower()
        nodes: Dict[str, Dict[str, Any]] = {}
        edges: Dict[str, Dict[str, Any]] = {}

        try:
            with self._session() as session:
                root_rec = session.run(
                    """
                    MATCH (n {address: $address, chain: $chain})
                    RETURN n.address AS address,
                           labels(n)[0] AS label,
                           n.is_root AS is_root,
                           n.on_attribution_path AS on_path,
                           [(n)<-[:HAS_ADDRESS]-(v:VASP) | v.name][0] AS vasp_name
                    LIMIT 1
                    """,
                    address=root,
                    chain=chain,
                ).single()

                if root_rec is None:
                    return None

                nodes[root] = {
                    "address": root_rec["address"],
                    "type": "root",
                    "depth": 0,
                    "vasp_name": root_rec["vasp_name"],
                    "on_attribution_path": root_rec["on_path"] or False,
                }

                frontier: Set[str] = {root}
                seen: Set[str] = {root}
                for depth in range(1, MAX_READ_DEPTH + 1):
                    if not frontier:
                        break
                    result = session.run(
                        """
                        UNWIND $addresses AS addr
                        MATCH (a {address: addr, chain: $chain})-[t:TRANSFERRED]->(b)
                        RETURN a.address AS source,
                               b.address AS target,
                               labels(b)[0] AS target_label,
                               t.edge_id AS edge_id,
                               t.tx_hash AS tx_hash,
                               t.value AS value,
                               t.timestamp AS timestamp,
                               t.block_number AS block_number,
                               t.fee AS fee,
                               t.status AS status,
                               t.asset AS asset,
                               b.on_attribution_path AS on_path,
                               [(b)<-[:HAS_ADDRESS]-(v:VASP) | v.name][0] AS vasp_name
                        """,
                        addresses=list(frontier),
                        chain=chain,
                    ).data()

                    next_frontier: Set[str] = set()
                    for rec in result:
                        target = rec["target"]
                        edges[rec["edge_id"] or f"{rec['tx_hash']}:{rec['source']}:{target}"] = {
                            "tx_hash": rec["tx_hash"],
                            "source": rec["source"],
                            "target": target,
                            "value": rec["value"] or 0.0,
                            "timestamp": rec["timestamp"],
                            "block_number": rec["block_number"],
                            "fee": rec["fee"] or 0.0,
                            "status": rec["status"],
                            "asset": rec["asset"],
                            "on_attribution_path": rec["on_path"] or False,
                        }
                        if target not in nodes:
                            nodes[target] = {
                                "address": target,
                                "type": "vasp" if rec["vasp_name"] else (
                                    "contract" if rec["target_label"] == "Contract" else "wallet"
                                ),
                                "depth": depth,
                                "vasp_name": rec["vasp_name"],
                                "on_attribution_path": rec["on_path"] or False,
                            }
                        if target not in seen:
                            seen.add(target)
                            next_frontier.add(target)
                    frontier = next_frontier

            return {
                "root": root,
                "nodes": list(nodes.values()),
                "edges": list(edges.values()),
            }
        except Exception as e:
            logger.warning(f"Failed to read graph from Neo4j: {e}")
            return None

    def annotate_wallet_ml(
        self,
        wallet_address: str,
        chain: str,
        ml_intelligence: Dict[str, Any],
    ) -> bool:
        """Additively annotate a Wallet node in Neo4j with ML intelligence properties.

        Strictly sets investigative ML metadata properties on the Wallet node;
        never creates or alters `(:VASP)-[:HAS_ADDRESS]->(:Wallet)` ownership edges.
        """
        if not ml_intelligence or not ml_intelligence.get("available") or not self.is_available():
            return False
        anomaly = ml_intelligence.get("anomaly_detection") or {}
        classification = ml_intelligence.get("classification") or {}
        clustering = ml_intelligence.get("clustering") or {}
        try:
            with self._session() as session:
                session.run(
                    """
                    MERGE (n:Wallet {address: $address, chain: $chain})
                    SET n.ml_anomaly_score = $anomaly_score,
                        n.ml_is_anomalous = $is_anomalous,
                        n.ml_predicted_category = $predicted_category,
                        n.ml_risk_probability = $risk_probability,
                        n.ml_cluster_id = $cluster_id,
                        n.ml_evaluated_at = $evaluated_at
                    """,
                    address=wallet_address.lower(),
                    chain=chain.lower(),
                    anomaly_score=anomaly.get("anomaly_score"),
                    is_anomalous=anomaly.get("is_anomalous"),
                    predicted_category=classification.get("predicted_category"),
                    risk_probability=classification.get("risk_probability"),
                    cluster_id=clustering.get("cluster_id"),
                    evaluated_at=ml_intelligence.get("evaluated_at"),
                )
            return True
        except Exception as exc:
            logger.warning(f"Failed to annotate Neo4j wallet ML properties (non-fatal): {exc}")
            return False

    def get_wallet_vasp_relationships(
        self, wallet_address: str, chain: str, max_hops: int = 3
    ) -> Dict[str, Any]:
        """Query Neo4j for known VASP relationships within `max_hops` of a wallet."""
        if not self.is_available():
            return {
                "neo4j_available": False,
                "connected_vasps": [],
                "connected_vasp_count": 0,
            }
        addr = wallet_address.lower()
        ch = chain.lower()
        hops = max(1, min(int(max_hops), 5))
        try:
            with self._session() as session:
                rows = session.run(
                    f"""
                    MATCH (w {{address: $address, chain: $chain}})
                    OPTIONAL MATCH p = (w)-[:TRANSFERRED*1..{hops}]-(target)<-[:HAS_ADDRESS]-(v:VASP)
                    WITH w, v, target, min(length(p)) AS min_hops
                    WHERE v IS NOT NULL
                    RETURN v.name AS vasp_name,
                           target.address AS vasp_address,
                           min_hops AS hops
                    ORDER BY min_hops ASC
                    LIMIT 10
                    """,
                    address=addr,
                    chain=ch,
                ).data()
                return {
                    "neo4j_available": True,
                    "connected_vasps": rows,
                    "connected_vasp_count": len(rows),
                }
        except Exception as exc:
            logger.debug(f"Neo4j VASP relationship lookup unavailable: {exc}")
            return {
                "neo4j_available": False,
                "connected_vasps": [],
                "connected_vasp_count": 0,
            }

    def close(self):
        if self._driver is not None:
            self._driver.close()
            self._driver = None


def get_graph_store() -> Neo4jGraphStore:
    return Neo4jGraphStore.instance()
