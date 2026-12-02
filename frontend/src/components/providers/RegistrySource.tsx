export function RegistrySource({ source }: { source: string | null }) {
  if (!source) return <>Source unrecorded</>;
  if (!source.startsWith('https://')) return <>{source.replaceAll('_', ' ')}</>;

  const url = URL.parse(source);
  if (!url) return <>{source}</>;
  const label = url.pathname.includes('DefiLlama/DefiLlama-Adapters') ? 'DefiLlama'
    : url.pathname.includes('ohhkaneda/cex-addresses-ethereum') ? 'Etherscan label archive'
    : url.pathname.includes('tradezon/cex-list') ? 'Tradezon wallet labels'
    : url.hostname === 'api2.bybit.com' ? 'Bybit reserve disclosure'
    : url.hostname.replace(/^www\./, '');
  return <a className="text-info hover:underline" target="_blank" rel="noreferrer" href={url.href}>{label}</a>;
}
