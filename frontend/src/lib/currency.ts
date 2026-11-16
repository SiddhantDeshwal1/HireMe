import { SalaryRange, SupportedCurrency } from '@/types/job';

export interface CurrencyConfig {
  code: SupportedCurrency;
  name: string;
  symbol: string;
  rate: number; // 1 USD = rate in target currency
  sliderMax: number;
  sliderStep: number;
  presetFloors: number[];
}

export const SUPPORTED_CURRENCIES: SupportedCurrency[] = [
  'USD',
  'EUR',
  'GBP',
  'INR',
  'CAD',
  'AUD',
  'SGD',
  'JPY',
  'CHF',
  'AED',
  'BRL',
  'CNY',
  'NZD',
  'SEK',
];

export const CURRENCY_MAP: Record<string, CurrencyConfig> = {
  USD: {
    code: 'USD',
    name: 'US Dollar',
    symbol: '$',
    rate: 1.0,
    sliderMax: 300000,
    sliderStep: 5000,
    presetFloors: [0, 50000, 100000, 150000, 200000],
  },
  EUR: {
    code: 'EUR',
    name: 'Euro',
    symbol: '€',
    rate: 0.92,
    sliderMax: 250000,
    sliderStep: 5000,
    presetFloors: [0, 40000, 80000, 120000, 160000],
  },
  GBP: {
    code: 'GBP',
    name: 'British Pound',
    symbol: '£',
    rate: 0.79,
    sliderMax: 200000,
    sliderStep: 5000,
    presetFloors: [0, 35000, 70000, 100000, 150000],
  },
  INR: {
    code: 'INR',
    name: 'Indian Rupee',
    symbol: '₹',
    rate: 85.0,
    sliderMax: 10000000,
    sliderStep: 100000,
    presetFloors: [0, 1000000, 2000000, 3000000, 5000000],
  },
  CAD: {
    code: 'CAD',
    name: 'Canadian Dollar',
    symbol: 'CA$',
    rate: 1.36,
    sliderMax: 350000,
    sliderStep: 5000,
    presetFloors: [0, 50000, 100000, 150000, 200000],
  },
  AUD: {
    code: 'AUD',
    name: 'Australian Dollar',
    symbol: 'A$',
    rate: 1.52,
    sliderMax: 400000,
    sliderStep: 5000,
    presetFloors: [0, 60000, 100000, 150000, 220000],
  },
  SGD: {
    code: 'SGD',
    name: 'Singapore Dollar',
    symbol: 'S$',
    rate: 1.34,
    sliderMax: 350000,
    sliderStep: 5000,
    presetFloors: [0, 50000, 100000, 150000, 200000],
  },
  JPY: {
    code: 'JPY',
    name: 'Japanese Yen',
    symbol: '¥',
    rate: 155.0,
    sliderMax: 40000000,
    sliderStep: 500000,
    presetFloors: [0, 5000000, 10000000, 15000000, 20000000],
  },
  CHF: {
    code: 'CHF',
    name: 'Swiss Franc',
    symbol: 'CHF',
    rate: 0.88,
    sliderMax: 300000,
    sliderStep: 5000,
    presetFloors: [0, 50000, 100000, 150000, 200000],
  },
  AED: {
    code: 'AED',
    name: 'UAE Dirham',
    symbol: 'AED',
    rate: 3.67,
    sliderMax: 1000000,
    sliderStep: 10000,
    presetFloors: [0, 150000, 300000, 450000, 600000],
  },
  BRL: {
    code: 'BRL',
    name: 'Brazilian Real',
    symbol: 'R$',
    rate: 5.75,
    sliderMax: 1500000,
    sliderStep: 20000,
    presetFloors: [0, 200000, 400000, 600000, 800000],
  },
  CNY: {
    code: 'CNY',
    name: 'Chinese Yuan',
    symbol: '¥',
    rate: 7.23,
    sliderMax: 2000000,
    sliderStep: 25000,
    presetFloors: [0, 300000, 600000, 900000, 1200000],
  },
  NZD: {
    code: 'NZD',
    name: 'New Zealand Dollar',
    symbol: 'NZ$',
    rate: 1.68,
    sliderMax: 400000,
    sliderStep: 5000,
    presetFloors: [0, 60000, 100000, 150000, 220000],
  },
  SEK: {
    code: 'SEK',
    name: 'Swedish Krona',
    symbol: 'kr',
    rate: 10.9,
    sliderMax: 3000000,
    sliderStep: 50000,
    presetFloors: [0, 400000, 800000, 1200000, 1600000],
  },
};

/**
 * Returns symbol for a currency code, falling back to '$'.
 */
export function getCurrencySymbol(currency: SupportedCurrency = 'USD'): string {
  return CURRENCY_MAP[currency]?.symbol || '$';
}

/**
 * Converts USD amount to target currency using CURRENCY_MAP exchange rate.
 */
export function convertUSDToCurrency(
  usdAmount: number,
  targetCurrency: SupportedCurrency = 'USD'
): number {
  if (usdAmount == null || isNaN(usdAmount)) return 0;
  const config = CURRENCY_MAP[targetCurrency];
  if (!config) return usdAmount;
  return usdAmount * config.rate;
}

/**
 * Converts local currency amount to USD using CURRENCY_MAP exchange rate.
 */
export function convertCurrencyToUSD(
  localAmount: number,
  sourceCurrency: SupportedCurrency = 'USD'
): number {
  if (localAmount == null || isNaN(localAmount)) return 0;
  const config = CURRENCY_MAP[sourceCurrency];
  if (!config || config.rate <= 0) return localAmount;
  return localAmount / config.rate;
}

/**
 * Formats a salary range for display based on the target currency and interval.
 * Handles hourly and yearly intervals, and Indian Rupee (INR) LPA formatting (e.g. "₹25.0 LPA").
 * Returns null if no disclosed pay is available.
 */
export function formatSalary(
  salary?: SalaryRange | null,
  targetCurrency: SupportedCurrency = 'USD',
  options?: { compact?: boolean }
): string | null {
  if (!salary) return null;
  if (salary.isPayDisclosed === false) return null;
  if (salary.min == null && salary.max == null) return null;
  if (salary.min === 0 && (salary.max === 0 || salary.max == null)) return null;

  const rawMin = salary.min != null ? salary.min : salary.max;
  const rawMax = salary.max != null ? salary.max : salary.min;
  if (rawMin == null) return null;

  const sourceCurrency = (salary.currency || 'USD').toUpperCase();
  const target = (targetCurrency || 'USD').toUpperCase();
  const interval = (salary.interval || 'yearly').toLowerCase();
  const isHourly = interval === 'hourly';

  // Convert to USD first, then to target currency
  const minUSD = convertCurrencyToUSD(rawMin, sourceCurrency);
  const maxUSD = rawMax != null ? convertCurrencyToUSD(rawMax, sourceCurrency) : minUSD;

  let targetMin = convertUSDToCurrency(minUSD, target);
  let targetMax = convertUSDToCurrency(maxUSD, target);

  // INR Formatting (Indian convention displays annual in Lakhs Per Annum: LPA)
  if (target === 'INR') {
    // If job was hourly, convert to annual assuming standard 2000 hours/year
    if (isHourly) {
      targetMin = targetMin * 2000;
      targetMax = targetMax * 2000;
    }
    const lpaMin = (targetMin / 100000).toFixed(1);
    const lpaMax = (targetMax / 100000).toFixed(1);

    if (lpaMin === lpaMax || !salary.max) {
      return `₹${lpaMin} LPA`;
    }
    return `₹${lpaMin} - ₹${lpaMax} LPA`;
  }

  const symbol = getCurrencySymbol(target);

  // Hourly display for other currencies
  if (isHourly) {
    const hMin = Math.round(targetMin);
    const hMax = Math.round(targetMax);
    if (hMin === hMax || !salary.max) {
      return `${symbol}${hMin}/hr`;
    }
    return `${symbol}${hMin} - ${symbol}${hMax}/hr`;
  }

  // Monthly display if explicitly specified
  if (interval === 'monthly') {
    const mMin = Math.round(targetMin);
    const mMax = Math.round(targetMax);
    if (mMin === mMax || !salary.max) {
      return `${symbol}${mMin}/mo`;
    }
    return `${symbol}${mMin} - ${symbol}${mMax}/mo`;
  }

  // Yearly / Annual display
  const kMin = Math.round(targetMin / 1000);
  const kMax = Math.round(targetMax / 1000);

  if (options?.compact) {
    if (kMin === kMax || !salary.max) {
      return `${symbol}${kMin}k`;
    }
    return `${symbol}${kMin}k - ${symbol}${kMax}k`;
  }

  if (kMin === kMax || !salary.max) {
    return `${symbol}${kMin}k / year`;
  }
  return `${symbol}${kMin}k - ${symbol}${kMax}k / year`;
}

/**
 * Formats a salary threshold for slider and filter labels (e.g. "$120k/yr" or "₹25.0 LPA").
 * Returns 'Any' when usdAmount is 0 or unassigned.
 */
export function formatSalaryFilterLabel(
  usdAmount: number,
  targetCurrency: SupportedCurrency = 'USD'
): string {
  if (!usdAmount || usdAmount <= 0) {
    return 'Any';
  }

  const target = (targetCurrency || 'USD').toUpperCase();
  if (target === 'INR') {
    const inrAmount = convertUSDToCurrency(usdAmount, 'INR');
    const lpa = (inrAmount / 100000).toFixed(1);
    return `₹${lpa} LPA`;
  }

  const localAmount = convertUSDToCurrency(usdAmount, target);
  const symbol = getCurrencySymbol(target);
  const k = Math.round(localAmount / 1000);
  return `${symbol}${k}k/yr`;
}
