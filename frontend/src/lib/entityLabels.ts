/**
 * Shared VASP / entity label formatter so the node pill, hover tooltip,
 * path caption, header badge, and Nearest VASP card always agree.
 */
export interface VaspEntityDisplay {
  /** Primary display name (e.g. "Binance 20", "Coinbase"). */
  title: string;
  /** Secondary descriptor (e.g. "Binance · hot wallet", "exchange"). */
  subtitle: string;
  /** Parent organization name for prose / KYC lead text (e.g. "Binance"). */
  organization: string;
}

const KNOWN_VASP_WALLET_LABELS: Record<
  string,
  { title: string; organization: string; walletRole: string }
> = {
  '0x4976a4a02f38326660d17bf34b431dc6e2eb2327': {
    title: 'Binance 20',
    organization: 'Binance',
    walletRole: 'hot wallet',
  },
};

export function formatVaspEntity(params: {
  vaspName?: string | null;
  vaspType?: string | null;
  address?: string | null;
  addressType?: string | null;
}): VaspEntityDisplay {
  const addr = (params.address || '').trim().toLowerCase();
  const rawName = (params.vaspName || '').trim();
  const known = KNOWN_VASP_WALLET_LABELS[addr];

  if (known && (!rawName || rawName.toLowerCase() === known.organization.toLowerCase())) {
    return {
      title: known.title,
      subtitle: `${known.organization} · ${known.walletRole}`,
      organization: known.organization,
    };
  }

  const org = rawName || 'VASP';
  const role = (params.addressType || params.vaspType || 'exchange').replace(/_/g, ' ');
  return {
    title: org,
    subtitle: `${org} · ${role}`,
    organization: org,
  };
}
