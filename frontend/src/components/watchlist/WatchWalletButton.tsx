'use client';

import { useEffect, useState } from 'react';
import { Check, Eye, Loader2 } from 'lucide-react';
import { listWatchlist, saveWatchWallet, watchlistError } from '@/lib/watchlist';

type WatchWalletProps = { address: string; chain: string; analysisId?: string };

export function WatchWalletButton(props: WatchWalletProps) {
  return <WalletControl key={`${props.chain}:${props.address}:${props.analysisId ?? ''}`} {...props} />;
}

function WalletControl({ address, chain, analysisId }: WatchWalletProps) {
  const [busy, setBusy] = useState(true);
  const [analysisOnList, setAnalysisOnList] = useState<string | null | undefined>(undefined);
  const [feedback, setFeedback] = useState<{ text: string; error?: boolean }>();
  const saved = analysisOnList !== undefined;
  const current = saved && (!analysisId || analysisOnList === analysisId || Boolean(feedback && !feedback.error));

  useEffect(() => {
    const controller = new AbortController();
    listWatchlist({ address, chain }, controller.signal)
      .then(([wallet]) => {
        if (!controller.signal.aborted) setAnalysisOnList(wallet?.analysis_id);
      })
      .catch(() => undefined)
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false);
      });
    return () => controller.abort();
  }, [address, chain]);

  async function save() {
    setFeedback(undefined);
    setBusy(true);
    try {
      const wallet = await saveWatchWallet({ address, chain, analysis_id: analysisId });
      setAnalysisOnList(wallet.analysis_id);
      setFeedback({ text: analysisId && analysisId !== wallet.analysis_id
        ? 'A newer analysis is already on the watchlist.'
        : 'Wallet is on the watchlist.' });
    } catch (error) {
      setFeedback({ text: watchlistError(error, 'Could not save wallet. Try again.'), error: true });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      <button type="button" className="btn-secondary" onClick={save} disabled={busy || current}>
        {busy ? <Loader2 className="animate-spin" size={14} /> : current ? <Check size={14} /> : <Eye size={14} />}
        {current ? 'On watchlist' : saved ? 'Update watchlist' : 'Add to watchlist'}
      </button>
      {feedback && <span className={`text-xs ${feedback.error ? 'text-crit' : 'text-good'}`} role={feedback.error ? 'alert' : 'status'}>{feedback.text}</span>}
    </div>
  );
}
