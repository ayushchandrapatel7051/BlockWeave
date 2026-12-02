export type ProviderLocation = {
  country: string;
  city?: string;
  lat: number;
  lng: number;
  source?: string;
  reference?: string;
};

// Each pin represents one disclosed location for a provider or one of its entities.
// Where only the country is disclosed, coordinates are a country-level reference point.
export const providerGeography: Partial<Record<string, ProviderLocation>> = {
  binance: {
    country: 'United Arab Emirates', city: 'Dubai', lat: 25.2, lng: 55.27,
    reference: 'Binance FZE', source: 'https://www.binance.com/en-AE/about',
  },
  bingx: {
    country: 'Lithuania', city: 'Vilnius', lat: 54.69, lng: 25.28,
    reference: 'BingX EU, UAB', source: 'https://www.registrucentras.lt/jar/infleid/download.do?oid=249765#page=127',
  },
  bitfinex: {
    country: 'British Virgin Islands', city: 'Road Town', lat: 18.43, lng: -64.62,
    reference: 'iFinex Inc.', source: 'https://www.bitfinex.com/legal/clarification-text/',
  },
  bitget: {
    country: 'Seychelles', city: 'Mont Fleuri', lat: -4.64, lng: 55.46,
    reference: 'BTG Technology Holdings Limited', source: 'https://www.bitget.com/asia/support/articles/12560603881449',
  },
  bithumb: {
    country: 'South Korea', city: 'Seoul', lat: 37.57, lng: 126.98,
    reference: 'Bithumb Co., Ltd.', source: 'https://www.bithumb.com/customer_support/center_customer',
  },
  bitmart: {
    country: 'Marshall Islands', city: 'Majuro', lat: 7.09, lng: 171.38,
    reference: 'GBM Global Inc.', source: 'https://www.bitmart.com/html/user_zendesk_sso?redirect=%2Fhc%2Fen-us%2Farticles%2F115004890354',
  },
  bitstamp: {
    country: 'Luxembourg', city: 'Luxembourg City', lat: 49.61, lng: 6.13,
    reference: 'Bitstamp Europe S.A.', source: 'https://assets.bitstamp.net/docs/whitepaper/W_2026_06_01.xhtml',
  },
  bybit: {
    country: 'United Arab Emirates', city: 'Dubai', lat: 25.2, lng: 55.27,
    reference: 'Bybit international headquarters', source: 'https://www.bybit.com/press/post/bybit-secures-vara-licence-for-exchange-services-in-dubai-bb294dd6a0a381467c8',
  },
  coinbase: {
    country: 'United States', city: 'New York', lat: 40.71, lng: -74.01,
    reference: 'Coinbase Global, Inc. mailing address', source: 'https://www.sec.gov/Archives/edgar/data/1679788/000167978826000015/coin-20251231.htm',
  },
  coinw: {
    country: 'Comoros', city: 'Mutsamudu', lat: -12.17, lng: 44.4,
    reference: 'COINW registered address', source: 'https://www.coinw.com/help-center/announcement-center/event/2025-09-15/legal-statement/6585',
  },
  'crypto.com': {
    country: 'Cayman Islands', city: 'Camana Bay', lat: 19.32, lng: -81.37,
    reference: 'Foris DAX Limited', source: 'https://crypto.com/eea/privacy/exchange',
  },
  'gate.io': {
    country: 'Malta', city: 'Msida', lat: 35.9, lng: 14.49,
    reference: 'Gate Technology Ltd', source: 'https://www.gate.com/en-eu/legal/user-agreement',
  },
  garantex: {
    country: 'Russia', city: 'Moscow', lat: 55.75, lng: 37.62,
    reference: 'Garantex Europe OÜ address listed by OFAC', source: 'https://ofac.treasury.gov/recent-actions/20220405',
  },
  gemini: {
    country: 'United States', city: 'New York', lat: 40.71, lng: -74.01,
    reference: 'Gemini Trust Company, LLC', source: 'https://developer.gemini.com/contact',
  },
  htx: {
    country: 'Panama', city: 'Panama City', lat: 8.98, lng: -79.52,
    reference: 'Huobi Global S.A. address in the UK designation notice', source: 'https://assets.publishing.service.gov.uk/media/6a2a9de71f6fa5c3377e5da7/Sanctions_Notice_Russia_26_May_2026.pdf#page=23',
  },
  kraken: {
    country: 'United States', city: 'Cheyenne', lat: 41.14, lng: -104.82,
    reference: 'Kraken US contracting entity', source: 'https://www.kraken.com/gb/legal/global-terms',
  },
  kucoin: {
    country: 'Seychelles', lat: -4.62, lng: 55.45,
    reference: 'Peken Global Limited incorporation', source: 'https://www.kucoin.com/id/announcement/en-assets-recovery-agreement',
  },
  lbank: {
    country: 'British Virgin Islands', city: 'Road Town', lat: 18.43, lng: -64.62,
    reference: 'LBK Exchange agreement address', source: 'https://www.lbank.com/de/support/articles/21436496711705',
  },
  mexc: {
    country: 'Comoros', city: 'Mutsamudu', lat: -12.17, lng: 44.4,
    reference: 'MEXC (Comoros) Ltd', source: 'https://www.mexc.com/he-IL/terms',
  },
  okx: {
    country: 'Seychelles', city: 'Eden Island', lat: -4.64, lng: 55.48,
    reference: 'OKX contact address for users outside listed regions', source: 'https://www.okx.com/en-gb/help/privacy-policy-statement',
  },
  upbit: {
    country: 'South Korea', city: 'Seoul', lat: 37.57, lng: 126.98,
    reference: 'Upbit Lounge', source: 'https://support.upbit.com/hc/en-us',
  },
  wazirx: {
    country: 'India', city: 'Thane', lat: 19.22, lng: 72.98,
    reference: 'Zanmai Labs Private Limited location listed by India’s DPIIT', source: 'https://www.dpiit.gov.in/static/uploads/2026/06/16bf836c4fc754f95b4392753adc7e04.pdf#page=18',
  },
  'xt.com': {
    country: 'Seychelles', lat: -4.62, lng: 55.45,
    reference: 'Provider-reported registration jurisdiction', source: 'https://www.xt.com/en/blog/post/xt-coms-security-protocols-explained-protecting-users-from-cyber-threats',
  },
};

export function providerLocation(key: string) {
  return Object.hasOwn(providerGeography, key) ? providerGeography[key] : undefined;
}

export function locationLabel(location: ProviderLocation) {
  return [location.city, location.country].filter(Boolean).join(', ');
}
