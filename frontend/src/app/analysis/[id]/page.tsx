import { Suspense } from 'react';
import AnalysisWorkspace from '@/components/analysis/AnalysisWorkspace';

export default async function AnalysisPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <Suspense fallback={<main className="workspace-page empty-state">Opening wallet analysis…</main>}>
      <AnalysisWorkspace key={id} id={id} />
    </Suspense>
  );
}
