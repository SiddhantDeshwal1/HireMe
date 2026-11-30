/** Known company aliases and domains share one identity for labels and assets. */
const COMPANY_IDENTITIES = [
  { name: 'Amazon', slug: 'amazon', aliases: ['amazon', 'amazon web services', 'aws', 'adci', 'asspl', 'adsipl', 'annapurna labs', 'pillpack', 'souq'], domains: ['amazon.com', 'amazon.jobs', 'aws.amazon.com'] },
  { name: 'Google', slug: 'google', aliases: ['google', 'alphabet'], domains: ['google.com', 'googlecareers.com'] },
  { name: 'Microsoft', slug: 'microsoft', aliases: ['microsoft'], domains: ['microsoft.com'] },
  { name: 'Netflix', slug: 'netflix', aliases: ['netflix'], domains: ['netflix.com'] },
  { name: 'Rubrik', slug: 'rubrik', aliases: ['rubrik'], domains: ['rubrik.com'] },
  { name: 'Uber', slug: 'uber', aliases: ['uber'], domains: ['uber.com'] },
  { name: 'Meta', slug: 'meta', aliases: ['meta', 'facebook'], domains: ['meta.com', 'metacareers.com', 'facebook.com'] },
  { name: 'Figma', slug: 'figma', aliases: ['figma'], domains: ['figma.com'] },
  { name: 'Stripe', slug: 'stripe', aliases: ['stripe'], domains: ['stripe.com'] },
  { name: 'Linear', slug: 'linear', aliases: ['linear'], domains: ['linear.app'] },
  { name: 'Supabase', slug: 'supabase', aliases: ['supabase'], domains: ['supabase.com'] },
  { name: 'Vercel', slug: 'vercel', aliases: ['vercel'], domains: ['vercel.com'] },
];

function getIdentity(companyName: string, companyDomain: string) {
  const name = companyName.toLowerCase().trim().replace(/[^a-z0-9]+/g, ' ').trim();
  let host = '';
  try {
    host = new URL(companyDomain.includes('://') ? companyDomain : `https://${companyDomain}`).hostname.toLowerCase();
  } catch {
    // A missing or invalid domain should never assign a different company identity.
  }
  return COMPANY_IDENTITIES.find(company =>
    company.aliases.some(alias => name === alias || name.startsWith(`${alias} `)) ||
    company.domains.some(domain => host === domain || host.endsWith(`.${domain}`))
  );
}

export function getCompanyLogo(companyName = '', companyDomain = '', rawLogoUrl?: string | null): string {
  const identity = getIdentity(companyName || '', companyDomain || '');
  if (identity) return `/logos/${identity.slug}.png`;

  // Keep valid supplied assets, including SVG; do not invent an Amazon fallback.
  if (rawLogoUrl?.startsWith('/') && !rawLogoUrl.startsWith('//')) return rawLogoUrl;
  if (rawLogoUrl) {
    try {
      const url = new URL(rawLogoUrl);
      if (url.protocol === 'https:') return url.href;
    } catch {
      // Unknown assets use the initials fallback in CompanyLogo.
    }
  }
  const slug = companyName.toLowerCase().replace(/[^a-z0-9]/g, '');
  return slug ? `/logos/${slug}.png` : '';
}

export function getCanonicalCompanyName(companyName = '', companyDomain = ''): string {
  return getIdentity(companyName || '', companyDomain || '')?.name || companyName.trim() || 'Company';
}
