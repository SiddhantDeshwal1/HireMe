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
  { name: 'Spotify', slug: 'spotify', aliases: ['spotify'], domains: ['spotify.com'] },
  { name: 'Airbnb', slug: 'airbnb', aliases: ['airbnb'], domains: ['airbnb.com'] },
  { name: 'Razorpay', slug: 'razorpay', aliases: ['razorpay'], domains: ['razorpay.com'] },
  { name: 'Swiggy', slug: 'swiggy', aliases: ['swiggy'], domains: ['swiggy.com'] },
  { name: 'Zomato', slug: 'zomato', aliases: ['zomato'], domains: ['zomato.com'] },
  { name: 'Postman', slug: 'postman', aliases: ['postman'], domains: ['postman.com'] },
  { name: 'Datadog', slug: 'datadog', aliases: ['datadog'], domains: ['datadoghq.com'] },
  { name: 'Shopify', slug: 'shopify', aliases: ['shopify'], domains: ['shopify.com'] },
  { name: 'OpenAI', slug: 'openai', aliases: ['openai'], domains: ['openai.com'] },
  { name: 'Anthropic', slug: 'anthropic', aliases: ['anthropic'], domains: ['anthropic.com'] },
  { name: 'Cloudflare', slug: 'cloudflare', aliases: ['cloudflare'], domains: ['cloudflare.com'] },
  { name: 'Atlassian', slug: 'atlassian', aliases: ['atlassian'], domains: ['atlassian.com'] },
  { name: 'GitLab', slug: 'gitlab', aliases: ['gitlab'], domains: ['gitlab.com'] },
  { name: 'Notion', slug: 'notion', aliases: ['notion', 'notion labs'], domains: ['notion.so', 'notion.com'] },
  { name: 'Discord', slug: 'discord', aliases: ['discord'], domains: ['discord.com'] },
  { name: 'Slack', slug: 'slack', aliases: ['slack'], domains: ['slack.com'] },
  { name: 'Coinbase', slug: 'coinbase', aliases: ['coinbase'], domains: ['coinbase.com'] },
  { name: 'Plaid', slug: 'plaid', aliases: ['plaid'], domains: ['plaid.com'] },
  { name: 'Instacart', slug: 'instacart', aliases: ['instacart'], domains: ['instacart.com'] },
  { name: 'Reddit', slug: 'reddit', aliases: ['reddit'], domains: ['reddit.com', 'redditinc.com'] },
  { name: 'Pinterest', slug: 'pinterest', aliases: ['pinterest'], domains: ['pinterest.com'] },
  { name: 'Okta', slug: 'okta', aliases: ['okta'], domains: ['okta.com'] },
  { name: 'MongoDB', slug: 'mongodb', aliases: ['mongodb'], domains: ['mongodb.com'] },
  { name: 'HashiCorp', slug: 'hashicorp', aliases: ['hashicorp'], domains: ['hashicorp.com'] },
  { name: 'Apple', slug: 'apple', aliases: ['apple'], domains: ['apple.com'] },
  { name: 'Adobe', slug: 'adobe', aliases: ['adobe'], domains: ['adobe.com'] },
  { name: 'NVIDIA', slug: 'nvidia', aliases: ['nvidia'], domains: ['nvidia.com'] },
  { name: 'Salesforce', slug: 'salesforce', aliases: ['salesforce'], domains: ['salesforce.com'] },
  { name: 'Snowflake', slug: 'snowflake', aliases: ['snowflake'], domains: ['snowflake.com'] },
  { name: 'Databricks', slug: 'databricks', aliases: ['databricks'], domains: ['databricks.com'] },
  { name: 'GitHub', slug: 'github', aliases: ['github'], domains: ['github.com'] },
  { name: 'LinkedIn', slug: 'linkedin', aliases: ['linkedin'], domains: ['linkedin.com'] },
  { name: 'Flipkart', slug: 'flipkart', aliases: ['flipkart'], domains: ['flipkart.com'] },
  { name: 'PhonePe', slug: 'phonepe', aliases: ['phonepe'], domains: ['phonepe.com'] },
  { name: 'Zerodha', slug: 'zerodha', aliases: ['zerodha'], domains: ['zerodha.com'] },
  { name: 'CRED', slug: 'cred', aliases: ['cred'], domains: ['cred.club'] },
  { name: 'Zoho', slug: 'zoho', aliases: ['zoho'], domains: ['zoho.com'] },
  { name: 'Freshworks', slug: 'freshworks', aliases: ['freshworks'], domains: ['freshworks.com'] },
  { name: 'PayPal', slug: 'paypal', aliases: ['paypal'], domains: ['paypal.com'] },
  { name: 'Dropbox', slug: 'dropbox', aliases: ['dropbox'], domains: ['dropbox.com'] },
  { name: 'Twilio', slug: 'twilio', aliases: ['twilio'], domains: ['twilio.com'] },
  { name: 'Confluent', slug: 'confluent', aliases: ['confluent'], domains: ['confluent.io'] },
  { name: 'Palantir', slug: 'palantir', aliases: ['palantir'], domains: ['palantir.com'] },
  { name: 'DoorDash', slug: 'doordash', aliases: ['doordash'], domains: ['doordash.com'] },
  { name: 'Lyft', slug: 'lyft', aliases: ['lyft'], domains: ['lyft.com'] },
  { name: 'Robinhood', slug: 'robinhood', aliases: ['robinhood'], domains: ['robinhood.com'] },
  { name: 'Block', slug: 'block', aliases: ['block', 'square'], domains: ['block.xyz', 'squareup.com'] },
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

export function getCompanyLogoSlug(companyName = '', companyDomain = ''): string {
  const identity = getIdentity(companyName || '', companyDomain || '');
  if (identity) return identity.slug;
  const fromName = companyName.toLowerCase().replace(/[^a-z0-9]/g, '');
  if (fromName) return fromName;
  if (companyDomain) {
    try {
      const host = new URL(companyDomain.includes('://') ? companyDomain : `https://${companyDomain}`).hostname.toLowerCase();
      return host.replace(/^www\./, '').split('.')[0]?.replace(/[^a-z0-9]/g, '') || '';
    } catch {
      return '';
    }
  }
  return '';
}

export function getCompanyLogo(companyName = '', companyDomain = '', rawLogoUrl?: string | null): string {
  // Prefer a scraped local asset when explicitly provided.
  if (rawLogoUrl?.startsWith('/logos/')) return rawLogoUrl;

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
  const slug = getCompanyLogoSlug(companyName, companyDomain);
  return slug ? `/logos/${slug}.png` : '';
}

export function getCanonicalCompanyName(companyName = '', companyDomain = ''): string {
  return getIdentity(companyName || '', companyDomain || '')?.name || companyName.trim() || 'Company';
}
