#!/usr/bin/env python
"""
Deterministic end-to-end VASP pipeline test.

Uses ONLY real data:
  * a VASP row that actually exists in vasp_clusters (verified at runtime),
  * a real on-chain wallet with confirmed transfers to that VASP.

Checks (in order):
  1. A real Ethereum VASP row is retrieved from the database.
  2. Direct lookup of that exact address returns the VASP.
  3. Batch lookup of that exact address returns the VASP.
  4. A graph containing that address marks the node as VASP.
  5. Tracing the real wallet produces an attribution path that includes it.
  6. Full analysis populates vasp_name / vasp_type / confidence / path.
  7. Graph and attribution remain separate concepts (graph ⊇ path).

Usage (inside the backend container or with a local venv):
    python -m scripts.test_vasp_pipeline
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.database.session import SessionLocal  # noqa: E402
from src.models import VASPCluster  # noqa: E402
from src.attribution import AttributionService  # noqa: E402
from src.attribution.tracer import TransactionTracer  # noqa: E402
from src.attribution.vasp_matcher import VASPMatcher  # noqa: E402

CHAIN = "ethereum"
# Real on-chain wallet that sent ETH directly to Coinbase hot wallets
# 0xa9d1e08c... and 0xb5d85cbf... (verified on Etherscan).
TEST_WALLET = "0x2b48ccc3f054f13a074267634099185467beba13"
EXPECTED_VASP_ADDRESS = "0xa9d1e08c7793af67e9d92fe308d5697fb81d3e43"
EXPECTED_VASP_NAME = "Coinbase"

PASSED = []
FAILED = []


def check(name: str, ok: bool, detail: str = ""):
    tag = "PASS" if ok else "FAIL"
    print(f"[{tag}] {name}" + (f" — {detail}" if detail else ""))
    (PASSED if ok else FAILED).append(name)


def main():
    db = SessionLocal()
    try:
        # ------------------------------------------------------------------
        # 1. Retrieve an actual VASP row from vasp_clusters
        # ------------------------------------------------------------------
        row = (
            db.query(VASPCluster)
            .filter(
                VASPCluster.chain == CHAIN,
                VASPCluster.address == EXPECTED_VASP_ADDRESS,
            )
            .first()
        )
        check(
            "1. real VASP row retrieved from vasp_clusters",
            row is not None,
            f"{row.vasp_name} ({row.address_type}, confidence={row.confidence}, "
            f"verified={row.verified})" if row else f"{EXPECTED_VASP_ADDRESS} not in DB",
        )
        if not row:
            print("FATAL: seed data missing the expected VASP — aborting")
            return 1
        if row.vasp_name != EXPECTED_VASP_NAME:
            print(f"FATAL: expected {EXPECTED_VASP_NAME}, DB says {row.vasp_name}")
            return 1

        matcher = VASPMatcher(db)

        # ------------------------------------------------------------------
        # 2. Direct lookup
        # ------------------------------------------------------------------
        direct = matcher.find_vasp_match(EXPECTED_VASP_ADDRESS, CHAIN)
        check(
            "2. direct lookup returns the VASP",
            direct is not None and direct.vasp_name == EXPECTED_VASP_NAME,
            f"matched={direct.matched_address if direct else None} "
            f"confidence={direct.cluster_confidence if direct else None}",
        )

        # Case-insensitivity: checksummed input must also match
        matcher.clear_cache()
        direct_cs = matcher.find_vasp_match(
            "0xA9D1E08C7793AF67E9D92FE308D5697FB81D3E43", CHAIN
        )
        check(
            "2b. direct lookup with checksummed casing still matches",
            direct_cs is not None and direct_cs.vasp_name == EXPECTED_VASP_NAME,
        )

        # ------------------------------------------------------------------
        # 3. Batch lookup
        # ------------------------------------------------------------------
        batch = matcher.find_vasp_matches_batch(
            [
                "0xA9D1E08C7793AF67E9D92FE308D5697FB81D3E43",  # checksummed VASP
                "0x2b48ccc3f054f13a074267634099185467beba13",  # plain wallet
                "0xB5d85CBf7cB3EE0D56b3bB207D5Fc4B82f43F511",  # second Coinbase wallet
            ],
            CHAIN,
        )
        check(
            "3. batch lookup returns the VASP",
            EXPECTED_VASP_ADDRESS in batch
            and batch[EXPECTED_VASP_ADDRESS].vasp_name == EXPECTED_VASP_NAME,
            f"{len(batch)} matches out of 3 addresses: {sorted(batch)}",
        )

        # ------------------------------------------------------------------
        # 4. Graph containing the address marks the node as VASP
        # ------------------------------------------------------------------
        service = AttributionService(db)
        tracer = TransactionTracer(CHAIN, max_depth=1)
        tracer._record_node(TEST_WALLET, 0, node_type="root")
        tracer._record_node("0xA9D1E08C7793AF67E9D92FE308D5697FB81D3E43", 1)
        graph = service._build_graph(
            tracer, TEST_WALLET, CHAIN,
            attribution_path=[TEST_WALLET, EXPECTED_VASP_ADDRESS],
            attribution_direction="outgoing",
        )
        vasp_nodes = [n for n in graph["nodes"] if n["type"] == "vasp"]
        check(
            "4. graph node for the VASP address is typed 'vasp'",
            len(vasp_nodes) == 1
            and vasp_nodes[0]["vasp_name"] == EXPECTED_VASP_NAME
            and vasp_nodes[0]["on_attribution_path"] is True,
            f"vasp nodes: {[(n['address'], n['vasp_name']) for n in vasp_nodes]}",
        )

        # ------------------------------------------------------------------
        # 5. Real trace produces an attribution path that includes the VASP
        # ------------------------------------------------------------------
        known = matcher.get_known_vasp_addresses(CHAIN)
        paths = asyncio.run(
            tracer.trace_forward(
                TEST_WALLET,
                target_addresses=known,
                max_depth=1,
                max_addresses=20,
                max_paths=5,
                deadline_seconds=120.0,
            )
        )
        hit_paths = [
            p for p in paths
            if EXPECTED_VASP_ADDRESS in [a.lower() for a in p.path]
        ]
        check(
            "5. trace of real wallet finds path to the VASP",
            len(hit_paths) >= 1,
            f"{len(paths)} paths: "
            + "; ".join(f"{'->'.join([a[:10] for a in p.path])} ({p.direction})" for p in paths[:3]),
        )

        # ------------------------------------------------------------------
        # 6. Full analysis populates attribution fields
        # ------------------------------------------------------------------
        result = asyncio.run(service.analyze_wallet(TEST_WALLET, chain=CHAIN, max_depth=1))
        attr = result.get("attribution") or {}
        graph = result.get("graph") or {}
        check(
            "6. analysis attributes the wallet to the expected VASP",
            result.get("status") == "success"
            and attr.get("vasp_name") == EXPECTED_VASP_NAME,
            f"status={result.get('status')} vasp={attr.get('vasp_name')} "
            f"confidence={attr.get('confidence_score')}% hops={attr.get('hops')}",
        )
        path_addrs = [a.lower() for a in attr.get("path", [])]
        check(
            "6b. attribution path includes the VASP deposit address",
            EXPECTED_VASP_ADDRESS in path_addrs,
            f"path={[a[:12] for a in attr.get('path', [])]}",
        )

        # ------------------------------------------------------------------
        # 7. Graph and attribution remain separate
        # ------------------------------------------------------------------
        graph_path = graph.get("attribution_path") or []
        check(
            "7. full graph kept independent from attribution path",
            len(graph.get("nodes", [])) > len(graph_path)
            and set(graph_path).issubset({n["id"] for n in graph.get("nodes", [])}),
            f"graph={len(graph.get('nodes', []))} nodes / "
            f"{len(graph.get('edges', []))} edges, attribution_path={len(graph_path)} nodes",
        )

    finally:
        db.close()

    print()
    print(f"RESULT: {len(PASSED)} passed, {len(FAILED)} failed")
    if FAILED:
        print("Failed checks:")
        for name in FAILED:
            print(f"  - {name}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
