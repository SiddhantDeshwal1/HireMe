import type { LucideIcon } from 'lucide-react';
import {
  Brain,
  Cloud,
  Code2,
  Database,
  Layout,
  Server,
  ShieldCheck,
} from 'lucide-react';

/**
 * 7 Technical Domain Groups
 */
export type SkillDomain =
  | 'Languages'
  | 'Frontend'
  | 'Backend'
  | 'Cloud & DevOps'
  | 'Databases'
  | 'AI/ML & Data'
  | 'Testing & Security';

export const SKILL_DOMAINS: SkillDomain[] = [
  'Languages',
  'Frontend',
  'Backend',
  'Cloud & DevOps',
  'Databases',
  'AI/ML & Data',
  'Testing & Security',
];

/**
 * Domain Icon Mappings (Lucide Icons)
 */
export const DOMAIN_ICONS: Record<SkillDomain, LucideIcon> = {
  Languages: Code2,
  Frontend: Layout,
  Backend: Server,
  'Cloud & DevOps': Cloud,
  Databases: Database,
  'AI/ML & Data': Brain,
  'Testing & Security': ShieldCheck,
};

export function getDomainIcon(domain: string): LucideIcon {
  return (DOMAIN_ICONS as Record<string, LucideIcon>)[domain] || Code2;
}

/**
 * Categorized Technical Taxonomy
 */
export const SKILL_TAXONOMY: Record<SkillDomain, string[]> = {
  Languages: [
    'JavaScript',
    'TypeScript',
    'Python',
    'Go',
    'Rust',
    'Java',
    'C++',
    'C#',
    'C',
    'Ruby',
    'PHP',
    'Swift',
    'Kotlin',
    'Scala',
    'Elixir',
    'Dart',
    'Shell',
    'Bash',
    'SQL',
    'HTML',
    'CSS',
    'R',
    'Julia',
    'Haskell',
    'Zig',
    'Lua',
    'Perl',
    'Groovy',
    'Objective-C',
    'Clojure',
    'Erlang',
  ],
  Frontend: [
    'React',
    'Next.js',
    'Vue',
    'Nuxt',
    'Angular',
    'Svelte',
    'SvelteKit',
    'Remix',
    'Tailwind CSS',
    'Redux',
    'Zustand',
    'MobX',
    'TanStack Query',
    'React Query',
    'Vite',
    'Webpack',
    'HTML5',
    'CSS3',
    'Sass',
    'SCSS',
    'WebGL',
    'Three.js',
    'React Native',
    'Flutter',
    'Electron',
    'Shadcn',
    'Radix UI',
    'Base UI',
    'Storybook',
    'Styled Components',
    'CSS Modules',
    'Emotion',
    'Framer Motion',
  ],
  Backend: [
    'Node.js',
    'Express',
    'NestJS',
    'FastAPI',
    'Django',
    'Flask',
    'Spring Boot',
    'Spring',
    'ASP.NET',
    '.NET',
    'Ruby on Rails',
    'Rails',
    'Gin',
    'Fiber',
    'GraphQL',
    'REST',
    'RESTful API',
    'gRPC',
    'Apollo',
    'Kafka',
    'RabbitMQ',
    'Celery',
    'BullMQ',
    'Microservices',
    'WebSockets',
    'Socket.io',
    'Nginx',
    'Envoy',
    'Event-Driven Architecture',
  ],
  'Cloud & DevOps': [
    'AWS',
    'Google Cloud',
    'GCP',
    'Azure',
    'Docker',
    'Kubernetes',
    'Terraform',
    'Helm',
    'CI/CD',
    'GitHub Actions',
    'GitLab CI',
    'Jenkins',
    'ArgoCD',
    'Serverless',
    'AWS Lambda',
    'ECS',
    'EKS',
    'Cloudflare',
    'Vercel',
    'Prometheus',
    'Grafana',
    'OpenTelemetry',
    'Datadog',
    'Ansible',
    'Linux',
    'Pulumi',
  ],
  Databases: [
    'PostgreSQL',
    'Postgres',
    'MySQL',
    'MongoDB',
    'Redis',
    'SQLite',
    'DynamoDB',
    'Cassandra',
    'Elasticsearch',
    'OpenSearch',
    'Neo4j',
    'ClickHouse',
    'Supabase',
    'Firebase',
    'Prisma',
    'Drizzle ORM',
    'TypeORM',
    'Mongoose',
    'CockroachDB',
    'Snowflake',
    'BigQuery',
    'MariaDB',
    'CouchDB',
  ],
  'AI/ML & Data': [
    'PyTorch',
    'TensorFlow',
    'Keras',
    'scikit-learn',
    'Hugging Face',
    'Transformers',
    'LangChain',
    'LlamaIndex',
    'OpenAI',
    'Anthropic',
    'Gemini',
    'Vector DB',
    'Pinecone',
    'ChromaDB',
    'Qdrant',
    'Milvus',
    'Weaviate',
    'Pandas',
    'NumPy',
    'Apache Spark',
    'Spark',
    'Apache Airflow',
    'Airflow',
    'Databricks',
    'LLMs',
    'NLP',
    'Computer Vision',
    'RAG',
    'Deep Learning',
    'Machine Learning',
    'Data Engineering',
    'Scipy',
    'ONNX',
  ],
  'Testing & Security': [
    'Jest',
    'Vitest',
    'Cypress',
    'Playwright',
    'Selenium',
    'React Testing Library',
    'Mocha',
    'Chai',
    'Pytest',
    'JUnit',
    'SonarQube',
    'OAuth',
    'OAuth2',
    'JWT',
    'OpenID Connect',
    'IAM',
    'SAML',
    'HashiCorp Vault',
    'Vault',
    'OWASP',
    'Penetration Testing',
    'SOC2',
    'Zero Trust',
    'Cryptography',
    'Snyk',
  ],
};

/**
 * Skill tiers for matching engine weighting:
 * Niche: 1.5x, Core: 1.2x, Utilities: 0.8x
 */
export type SkillTier = 'niche' | 'core' | 'utility';

const NICHE_SKILLS = new Set<string>([
  'rust',
  'elixir',
  'julia',
  'zig',
  'haskell',
  'scala',
  'clojure',
  'erlang',
  'pytorch',
  'tensorflow',
  'transformers',
  'hugging face',
  'langchain',
  'llamaindex',
  'vector db',
  'pinecone',
  'chromadb',
  'qdrant',
  'milvus',
  'weaviate',
  'llms',
  'nlp',
  'computer vision',
  'rag',
  'deep learning',
  'spark',
  'apache spark',
  'airflow',
  'apache airflow',
  'databricks',
  'kubernetes',
  'terraform',
  'argocd',
  'opentelemetry',
  'datadog',
  'cassandra',
  'neo4j',
  'clickhouse',
  'cockroachdb',
  'snowflake',
  'bigquery',
  'grpc',
  'kafka',
  'webgl',
  'three.js',
  'zero trust',
  'cryptography',
  'vault',
  'hashicorp vault',
  'penetration testing',
]);

const UTILITY_SKILLS = new Set<string>([
  'git',
  'github',
  'gitlab',
  'html',
  'html5',
  'css',
  'css3',
  'sass',
  'scss',
  'bash',
  'shell',
  'linux',
  'rest',
  'restful api',
  'json',
  'jira',
  'agile',
  'scrum',
  'vite',
  'webpack',
  'npm',
  'yarn',
  'pnpm',
  'postman',
  'storybook',
  'styled components',
  'css modules',
]);

export function getSkillTier(skill: string): SkillTier {
  const normalized = skill.trim().toLowerCase();
  if (NICHE_SKILLS.has(normalized)) return 'niche';
  if (UTILITY_SKILLS.has(normalized)) return 'utility';
  return 'core';
}

export function getSkillWeight(skill: string): number {
  const tier = getSkillTier(skill);
  if (tier === 'niche') return 1.5;
  if (tier === 'utility') return 0.8;
  return 1.2;
}

/**
 * Build inverted domain lookup map
 */
const SKILL_TO_DOMAIN_MAP = new Map<string, SkillDomain>();
for (const [domain, skills] of Object.entries(SKILL_TAXONOMY)) {
  for (const s of skills) {
    SKILL_TO_DOMAIN_MAP.set(s.toLowerCase(), domain as SkillDomain);
  }
}

export function getSkillDomain(skill: string): SkillDomain | null {
  const normalized = skill.trim().toLowerCase();
  return SKILL_TO_DOMAIN_MAP.get(normalized) || null;
}

/**
 * Normalizes skill strings for reliable matching (e.g., 'react.js' -> 'react', 'nextjs' -> 'next.js')
 */
export function normalizeSkill(skill: string): string {
  const s = skill.trim().toLowerCase();
  if (s === 'reactjs' || s === 'react.js') return 'react';
  if (s === 'nextjs' || s === 'next.js') return 'next.js';
  if (s === 'vuejs' || s === 'vue.js') return 'vue';
  if (s === 'nodejs' || s === 'node.js') return 'node.js';
  if (s === 'ts' || s === 'typescript') return 'typescript';
  if (s === 'js' || s === 'javascript') return 'javascript';
  if (s === 'postgres' || s === 'postgresql') return 'postgresql';
  if (s === 'k8s' || s === 'kubernetes') return 'kubernetes';
  if (s === 'aws' || s === 'amazon web services') return 'aws';
  if (s === 'gcp' || s === 'google cloud' || s === 'google cloud platform') return 'gcp';
  if (s === 'golang' || s === 'go') return 'go';
  if (s === 'csharp' || s === 'c#') return 'c#';
  if (s === 'cpp' || s === 'c++') return 'c++';
  if (s === 'tailwind' || s === 'tailwindcss') return 'tailwind css';
  if (s === 'mongo' || s === 'mongodb') return 'mongodb';
  if (s === 'llm' || s === 'llms') return 'llms';
  return s;
}

/**
 * Precompiled skill scanner rules for client-side keyword extraction
 */
interface ScannerRule {
  canonical: string;
  regex: RegExp;
}

const SCANNER_RULES: ScannerRule[] = [
  // Special characters & boundary-sensitive skills
  { canonical: 'C++', regex: /\bc\+\+(?=[^a-z0-9]|$)/i },
  { canonical: 'C#', regex: /\bc#(?=[^a-z0-9]|$)/i },
  { canonical: '.NET', regex: /(?:^|[^a-z0-9])\.net\b/i },
  { canonical: 'CI/CD', regex: /\bci[\/-]cd\b/i },
  { canonical: 'Go', regex: /\bgolang\b|\bgo\s*(?:\/|,|and|or|\blang\b|\bbackend\b|\bengineer\b|\bdeveloper\b)/i },
  { canonical: 'React', regex: /\breact(?:\.js)?\b/i },
  { canonical: 'Next.js', regex: /\bnext(?:\.js)?\b/i },
  { canonical: 'Vue', regex: /\bvue(?:\.js)?\b/i },
  { canonical: 'Nuxt', regex: /\bnuxt(?:\.js)?\b/i },
  { canonical: 'Angular', regex: /\bangular(?:\.js)?\b/i },
  { canonical: 'Node.js', regex: /\bnode(?:\.js)?\b/i },
  { canonical: 'Express', regex: /\bexpress(?:\.js)?\b/i },
  { canonical: 'NestJS', regex: /\bnest(?:\.js)?\b/i },
  { canonical: 'TypeScript', regex: /\b(?:typescript|ts)\b/i },
  { canonical: 'JavaScript', regex: /\b(?:javascript|js)\b/i },
  { canonical: 'PostgreSQL', regex: /\b(?:postgres|postgresql)\b/i },
  { canonical: 'Kubernetes', regex: /\b(?:kubernetes|k8s)\b/i },
  { canonical: 'AWS', regex: /\b(?:aws|amazon web services)\b/i },
  { canonical: 'GCP', regex: /\b(?:gcp|google cloud(?: platform)?)\b/i },
  { canonical: 'Azure', regex: /\bazure\b/i },
  { canonical: 'Docker', regex: /\bdocker\b/i },
  { canonical: 'Terraform', regex: /\bterraform\b/i },
  { canonical: 'GraphQL', regex: /\bgraphql\b/i },
  { canonical: 'REST', regex: /\brest(?:ful)?\b/i },
  { canonical: 'gRPC', regex: /\bgrpc\b/i },
  { canonical: 'Tailwind CSS', regex: /\btailwind(?:css)?\b/i },
  { canonical: 'Redis', regex: /\bredis\b/i },
  { canonical: 'MongoDB', regex: /\bmongo(?:db)?\b/i },
  { canonical: 'MySQL', regex: /\bmysql\b/i },
  { canonical: 'SQLite', regex: /\bsqlite\b/i },
  { canonical: 'Kafka', regex: /\bkafka\b/i },
  { canonical: 'RabbitMQ', regex: /\brabbitmq\b/i },
  { canonical: 'PyTorch', regex: /\bpytorch\b/i },
  { canonical: 'TensorFlow', regex: /\btensorflow\b/i },
  { canonical: 'LLMs', regex: /\b(?:llm|llms|large language models?)\b/i },
  { canonical: 'RAG', regex: /\brag\b|\bretrieval[- ]augmented generation\b/i },
  { canonical: 'LangChain', regex: /\blangchain\b/i },
  { canonical: 'LlamaIndex', regex: /\bllamaindex\b/i },
  { canonical: 'Python', regex: /\bpython\b/i },
  { canonical: 'Java', regex: /\bjava\b(?!\s*script)/i },
  { canonical: 'Rust', regex: /\brust\b/i },
  { canonical: 'Ruby on Rails', regex: /\b(?:ruby\s+on\s+rails|rails)\b/i },
  { canonical: 'FastAPI', regex: /\bfastapi\b/i },
  { canonical: 'Django', regex: /\bdjango\b/i },
  { canonical: 'Flask', regex: /\bflask\b/i },
  { canonical: 'Spring Boot', regex: /\bspring(?:\s+boot)?\b/i },
  { canonical: 'Microservices', regex: /\bmicroservices\b/i },
  { canonical: 'Jest', regex: /\bjest\b/i },
  { canonical: 'Vitest', regex: /\bvitest\b/i },
  { canonical: 'Cypress', regex: /\bcypress\b/i },
  { canonical: 'Playwright', regex: /\bplaywright\b/i },
  { canonical: 'OAuth', regex: /\boauth(?:2(?:\.0)?)?\b/i },
  { canonical: 'JWT', regex: /\bjwt\b/i },
  { canonical: 'Git', regex: /\bgit\b(?!\s*hub|\s*lab)/i },
  { canonical: 'GitHub Actions', regex: /\bgithub\s+actions\b/i },
  { canonical: 'Supabase', regex: /\bsupabase\b/i },
  { canonical: 'Firebase', regex: /\bfirebase\b/i },
  { canonical: 'Prisma', regex: /\bprisma\b/i },
  { canonical: 'Snowflake', regex: /\bsnowflake\b/i },
  { canonical: 'Databricks', regex: /\bdatabricks\b/i },
  { canonical: 'Apache Spark', regex: /\b(?:apache\s+)?spark\b/i },
  { canonical: 'Apache Airflow', regex: /\b(?:apache\s+)?airflow\b/i },
  { canonical: 'Elasticsearch', regex: /\b(?:elasticsearch|elastic search)\b/i },
  { canonical: 'OpenSearch', regex: /\bopensearch\b/i },
  { canonical: 'ClickHouse', regex: /\bclickhouse\b/i },
  { canonical: 'CockroachDB', regex: /\bcockroachdb\b/i },
  { canonical: 'Pandas', regex: /\bpandas\b/i },
  { canonical: 'NumPy', regex: /\bnumpy\b/i },
  { canonical: 'Three.js', regex: /\bthree(?:\.js)?\b/i },
  { canonical: 'WebGL', regex: /\bwebgl\b/i },
  { canonical: 'React Native', regex: /\breact\s+native\b/i },
  { canonical: 'Flutter', regex: /\bflutter\b/i },
  { canonical: 'Electron', regex: /\belectron\b/i },
  { canonical: 'Radix UI', regex: /\bradix(?:\s+ui)?\b/i },
  { canonical: 'Shadcn', regex: /\bshadcn(?:\/ui)?\b/i },
];

/**
 * Client-side keyword scanner function.
 * Extracts technical skills on the fly from job descriptions or resume text.
 */
export function scanSkillsFromDescription(description: string): string[] {
  if (!description || typeof description !== 'string') return [];

  // Strip basic HTML tags and normalize extra whitespace
  const sanitized = description.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ');
  const detected = new Set<string>();

  for (const rule of SCANNER_RULES) {
    if (rule.regex.test(sanitized)) {
      detected.add(rule.canonical);
    }
  }

  // Also check any taxonomy terms not covered by specific scanner rules
  for (const [domain, skills] of Object.entries(SKILL_TAXONOMY)) {
    for (const skill of skills) {
      if (detected.has(skill)) continue;
      // Skip very short generic words to prevent false positives
      if (skill.length <= 2) continue;
      const escaped = skill.replace(/[-/\\^$*+?.()|[\]{}]/g, '\\$&');
      const genericRegex = new RegExp(`\\b${escaped}\\b`, 'i');
      if (genericRegex.test(sanitized)) {
        detected.add(skill);
      }
    }
  }

  return Array.from(detected);
}

/**
 * Categorize a list of skills into the 7 technical domain groups.
 */
export function categorizeSkills(skills: string[]): Record<string, string[]> {
  const result: Record<string, string[]> = {
    Languages: [],
    Frontend: [],
    Backend: [],
    'Cloud & DevOps': [],
    Databases: [],
    'AI/ML & Data': [],
    'Testing & Security': [],
  };

  const other: string[] = [];

  for (const skill of skills) {
    if (!skill) continue;
    const domain = getSkillDomain(skill);
    if (domain) {
      if (!result[domain].includes(skill)) {
        result[domain].push(skill);
      }
    } else {
      if (!other.includes(skill)) {
        other.push(skill);
      }
    }
  }

  if (other.length > 0) {
    result['Other'] = other;
  }

  return result;
}

/**
 * Calculate skill match ratio between job required skills and candidate skills.
 */
export function getSkillMatchRatio(
  jobSkills: string[],
  candidateSkills: string[]
): { matched: string[]; missing: string[]; ratio: number } {
  if (!jobSkills || jobSkills.length === 0) {
    return { matched: [], missing: [], ratio: 1 };
  }

  const candSet = new Set((candidateSkills || []).map(normalizeSkill));
  const matched: string[] = [];
  const missing: string[] = [];

  for (const skill of jobSkills) {
    const norm = normalizeSkill(skill);
    if (candSet.has(norm)) {
      matched.push(skill);
    } else {
      missing.push(skill);
    }
  }

  const rawRatio = matched.length / jobSkills.length;
  const ratio = Number(rawRatio.toFixed(2));

  return { matched, missing, ratio };
}

/**
 * Deduplicated, sorted flat list of all taxonomy skills plus extended ecosystem skills.
 */
export const ALL_COMPREHENSIVE_SKILLS: string[] = Array.from(
  new Set([
    ...Object.values(SKILL_TAXONOMY).flat(),
    // Extended ecosystems, systems, tools, and infra
    'Solidity', 'WebAssembly', 'Wasm', 'eBPF', 'Linux Kernel', 'CUDA',
    'OpenCL', 'WebGL', 'WebGPU', 'Tailwind CSS', 'Next.js', 'React', 'TypeScript',
    'JavaScript', 'Python', 'Go', 'Rust', 'Java', 'C++', 'C#', 'Swift', 'Kotlin',
    'FastAPI', 'Node.js', 'Express', 'Django', 'Flask', 'Spring Boot', 'GraphQL',
    'PostgreSQL', 'MySQL', 'MongoDB', 'Redis', 'Elasticsearch', 'Docker',
    'Kubernetes', 'AWS', 'GCP', 'Azure', 'Terraform', 'CI/CD', 'GitHub Actions',
    'Kafka', 'RabbitMQ', 'Celery', 'Airflow', 'Spark', 'Databricks', 'Snowflake',
    'BigQuery', 'PyTorch', 'TensorFlow', 'LangChain', 'LlamaIndex', 'OpenAI',
    'Anthropic', 'Hugging Face', 'Vector DB', 'Pinecone', 'ChromaDB', 'Qdrant',
    'Milvus', 'Weaviate', 'Pandas', 'NumPy', 'scikit-learn', 'RAG', 'LLMs',
    'Computer Vision', 'NLP', 'Playwright', 'Cypress', 'Jest', 'Vitest',
    'React Native', 'Flutter', 'SwiftUI', 'Android', 'iOS', 'gRPC', 'WebSockets',
    'Prisma', 'Drizzle ORM', 'Supabase', 'Firebase', 'Prometheus', 'Grafana',
    'OpenTelemetry', 'Datadog', 'ArgoCD', 'Helm', 'Vercel', 'Cloudflare'
  ])
).sort((a, b) => a.localeCompare(b));

/**
 * Live search through the comprehensive skills taxonomy.
 */
export function searchComprehensiveSkills(
  query: string,
  selected: string[] = [],
  limit = 15
): string[] {
  const q = query.trim().toLowerCase();
  const selectedSet = new Set(selected.map((s) => s.toLowerCase()));

  if (!q) {
    const popularPicks = [
      'TypeScript',
      'Python',
      'React',
      'Node.js',
      'Go',
      'Rust',
      'Next.js',
      'AWS',
      'Kubernetes',
      'Docker',
      'PostgreSQL',
      'PyTorch',
      'GraphQL',
      'Tailwind CSS',
    ];
    return popularPicks.filter((p) => !selectedSet.has(p.toLowerCase()));
  }

  const prefixMatches: string[] = [];
  const containsMatches: string[] = [];

  for (const sk of ALL_COMPREHENSIVE_SKILLS) {
    const skLower = sk.toLowerCase();
    if (selectedSet.has(skLower)) continue;

    if (skLower.startsWith(q)) {
      prefixMatches.push(sk);
    } else if (skLower.includes(q)) {
      containsMatches.push(sk);
    }
  }

  return [...prefixMatches, ...containsMatches].slice(0, limit);
}

