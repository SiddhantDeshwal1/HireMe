"""
HireMe Skill Extractor & Taxonomy Engine
========================================
Comprehensive 250+ technical skill taxonomy across 7 categories with
context-aware regular expressions and negative disambiguation filters.

Categories:
- languages
- frontend
- backend
- cloud
- databases
- aiml
- testing_security
"""
from __future__ import annotations

import html
import re
from typing import Any

# ─────────────────────────────────────────────────────────────────────────────
# 1. Skill Taxonomy Definitions: (Canonical Name, Regex Pattern)
# ─────────────────────────────────────────────────────────────────────────────

LANGUAGES: list[tuple[str, str]] = [
    ("Python", r"\bpython(?:\d)?\b"),
    ("TypeScript", r"\btypescript\b|\bts(?=\s*(?:developer|engineer|code|frontend|backend|strict))"),
    ("JavaScript", r"\bjavascript\b|\b(?:vanilla\s+)?js\b(?!\s+(?:syntax|team|code|app|file))"),
    ("Go", r"\bgolang\b|\bgo\s+(?:lang|language|developer|engineer|code|backend|programming)\b"),
    ("Rust", r"\brust\b(?:\s+(?:lang|language|programming|developer|engineer))?"),
    ("Java", r"\bjava\b(?!\s*script)"),
    ("C++", r"(?:^|(?<=[^a-zA-Z0-9#+]))c\+\+(?=[^a-zA-Z0-9#+]|$)"),
    ("C#", r"(?:^|(?<=[^a-zA-Z0-9#+]))c#(?=[^a-zA-Z0-9#+]|$)"),
    ("C", r"\b(?:c\s+programming|c\s+language|ansi\s+c|embedded\s+c)\b|\bc\s*\/\s*c\+\+|\bc\s+and\s+c\+\+|\bproficien(?:t|cy)\s+in\s+c\b"),
    ("Ruby", r"\bruby\b(?!\s*on\s*rails)"),
    ("PHP", r"\bphp(?:\d)?\b"),
    ("Swift", r"\bswift\b(?:\s+(?:lang|language|ios|developer))?"),
    ("Kotlin", r"\bkotlin\b"),
    ("Scala", r"\bscala\b"),
    ("SQL", r"\bsql\b(?!\s*server)"),
    ("R", r"\br\s+(?:programming|language|scripting|package|stats)\b|\br-project\b|\brstats\b|(?:\b(?:python|sql|sas|matlab|julia)\s*(?:,|/|and)\s*)r\b|\br\s*(?:,|/|and)\s*(?:python|sql|sas|matlab)\b"),
    ("Dart", r"\bdart(?:\s+(?:lang|language|programming|sdk))?\b"),
    ("Elixir", r"\belixir\b"),
    ("Erlang", r"\berlang\b"),
    ("Haskell", r"\bhaskell\b"),
    ("Shell/Bash", r"\b(?:bash|shell\s+scripting|shell\s+script|sh|zsh)\b"),
    ("Lua", r"\blua\b"),
    ("Perl", r"\bperl\b"),
    ("Julia", r"\bjulia(?:\s+(?:lang|language))?\b"),
    ("Clojure", r"\bclojure\b"),
    ("Groovy", r"\bgroovy\b"),
    ("Objective-C", r"\bobjective-c\b|\bobjc\b"),
    ("F#", r"(?:^|(?<=[^a-zA-Z0-9#+]))f#(?=[^a-zA-Z0-9#+]|$)"),
    ("OCaml", r"\bocaml\b"),
    ("Zig", r"\bzig(?:\s+(?:lang|language))?\b"),
    ("Fortran", r"\bfortran\b"),
    ("COBOL", r"\bcobol\b"),
    ("Assembly", r"\b(?:assembly|x86|x86[-_]64|arm\s+assembly)\b"),
    ("PowerShell", r"\bpowershell\b"),
    ("Solidity", r"\bsolidity\b"),
]

FRONTEND: list[tuple[str, str]] = [
    ("React", r"\breact(?:\.js|js)?\b(?![-_]native)"),
    ("Next.js", r"\bnext(?:\.js|js)\b"),
    ("Vue.js", r"\bvue(?:\.js|js)?\b"),
    ("Nuxt.js", r"\bnuxt(?:\.js|js)?\b"),
    ("Angular", r"\bangular(?:\.js|js)?\b"),
    ("Svelte", r"\bsvelte\b(?!kit)"),
    ("SvelteKit", r"\bsveltekit\b|\bsvelte-kit\b"),
    ("Remix", r"\bremix(?:\.run)?\b(?:\s+(?:framework|app))?"),
    ("Astro", r"\bastro(?:\.build)?\b"),
    ("SolidJS", r"\bsolid(?:\.js|js)?\b"),
    ("Tailwind CSS", r"\btailwind(?:\s*css)?\b"),
    ("HTML5", r"\bhtml5?\b"),
    ("CSS3", r"\bcss3?\b"),
    ("Sass/SCSS", r"\b(?:sass|scss)\b"),
    ("Radix UI", r"\bradix(?:\s*ui)?\b"),
    ("shadcn/ui", r"\bshadcn(?:\/ui)?\b"),
    ("Chakra UI", r"\bchakra(?:\s*ui)?\b"),
    ("MUI", r"\b(?:material[- ]ui|mui)\b"),
    ("Redux", r"\bredux(?:\s*toolkit)?\b"),
    ("Zustand", r"\bzustand\b"),
    ("MobX", r"\bmobx\b"),
    ("TanStack Query", r"\btanstack(?:\s*query)?\b|\breact[- ]query\b"),
    ("Vite", r"\bvite(?:\.js)?\b"),
    ("Webpack", r"\bwebpack\b"),
    ("WebAssembly", r"\b(?:webassembly|wasm)\b"),
    ("WebGL", r"\bwebgl\b"),
    ("Three.js", r"\bthree(?:\.js|js)\b"),
    ("Framer Motion", r"\bframer[- ]motion\b"),
    ("React Native", r"\breact[- ]native\b"),
    ("Flutter", r"\bflutter\b"),
    ("Electron", r"\belectron(?:\.js)?\b"),
    ("Storybook", r"\bstorybook\b"),
    ("Ant Design", r"\bant[- ]design\b|\bantd\b"),
    ("Bootstrap", r"\bbootstrap(?:\d)?\b"),
    ("Bulma", r"\bbulma\b"),
    ("Styled Components", r"\bstyled[- ]components\b"),
    ("Emotion", r"\bemotion(?:\.js)?\s+(?:css|styled)\b|\b@emotion\b"),
    ("Recoil", r"\brecoil(?:\.js)?\b"),
    ("Jotai", r"\bjotai\b"),
    ("Pinia", r"\bpinia\b"),
    ("Vuex", r"\bvuex\b"),
    ("Apollo Client", r"\bapollo\s+client\b"),
    ("Relay", r"\brelay\s+(?:graphql|framework|js)\b"),
    ("Ionic", r"\bionic(?:\s+framework)?\b"),
    ("Capacitor", r"\bcapacitor(?:\.js)?\b"),
    ("Stencil", r"\bstencil(?:\.js|js)\b"),
    ("Babel", r"\bbabel(?:\.js)?\b"),
    ("Rollup", r"\brollup(?:\.js)?\b"),
    ("Parcel", r"\bparcel(?:\.js)?\b"),
    ("esbuild", r"\besbuild\b"),
    ("Turbopack", r"\bturbopack\b"),
    ("Turborepo", r"\bturborepo\b"),
    ("PWA", r"\bpwa\b|\bprogressive\s+web\s+apps?\b"),
    ("D3.js", r"\bd3(?:\.js|js)?\b"),
    ("Chart.js", r"\bchart(?:\.js|js)\b"),
    ("GSAP", r"\bgsap\b|\bgreen[- ]sock\b"),
    ("PixiJS", r"\bpixi(?:\.js|js)?\b"),
    ("Canvas API", r"\bcanvas\s+api\b|\bhtml5\s+canvas\b"),
    ("Alpine.js", r"\balpine(?:\.js|js)?\b"),
    ("HTMX", r"\bhtmx\b"),
    ("Lit", r"\blit(?:\.dev|[- ]element|[- ]html)?\b"),
    ("jQuery", r"\bjquery\b"),
]

BACKEND: list[tuple[str, str]] = [
    ("Node.js", r"\bnode(?:\.js|js)\b"),
    ("FastAPI", r"\bfastapi\b"),
    ("Django", r"\bdjango\b"),
    ("Flask", r"\bflask\b"),
    ("Express.js", r"\bexpress(?:\.js|js)\b"),
    ("NestJS", r"\bnest(?:\.js|js)\b"),
    ("Spring Boot", r"\bspring\s+boot\b|\bspring-boot\b"),
    ("ASP.NET Core", r"\basp\.net(?:\s+core)?\b|\b\.net\s+core\b"),
    ("Ruby on Rails", r"\bruby\s+on\s+rails\b|\brails\b"),
    ("Phoenix", r"\bphoenix\s+framework\b|\belixir\s+phoenix\b|\bphoenix\s+liveview\b"),
    ("Gin", r"\bgin\s+(?:framework|web|router|go|golang)\b"),
    ("Fiber", r"\bfiber\s+(?:framework|go|golang)\b"),
    ("GraphQL", r"\bgraphql\b"),
    ("REST API", r"\brest(?:ful)?\s+apis?\b|\brestful\b"),
    ("gRPC", r"\bgrpc\b"),
    ("WebSockets", r"\bwebsockets?\b"),
    ("Protobuf", r"\bprotobuf(?:s)?\b|\bprotocol\s+buffers?\b"),
    ("Microservices", r"\bmicroservices?\b|\bmicro-services?\b"),
    ("Distributed Systems", r"\bdistributed\s+systems?\b"),
    ("Event-Driven Architecture", r"\bevent[- ]driven(?:\s+architecture)?\b|\beda\b"),
    ("Celery", r"\bcelery\b"),
    ("BullMQ", r"\bbullmq\b|\bbull\s+queue\b"),
    ("RabbitMQ", r"\brabbitmq\b"),
    ("Apache Kafka", r"\b(?:apache\s+)?kafka\b"),
    ("Laravel", r"\blaravel\b"),
    ("Symfony", r"\bsymfony\b"),
    ("Fastify", r"\bfastify\b"),
    ("Koa", r"\bkoa(?:\.js)?\b"),
    ("Hono", r"\bhono(?:\.dev|js)?\b"),
    ("Spring Framework", r"\bspring\s+framework\b|\bspring\s+mvc\b"),
    ("Quarkus", r"\bquarkus\b"),
    ("Micronaut", r"\bmicronaut\b"),
    ("Actix", r"\bactix(?:\s*web)?\b"),
    ("Axum", r"\baxum\b"),
    ("Rocket", r"\brocket\s+(?:framework|rust)\b"),
    ("Sidekiq", r"\bsidekiq\b"),
    ("ActiveMQ", r"\bactivemq\b"),
    ("NATS", r"\bnats(?:\.io)?\b"),
    ("ZeroMQ", r"\bzeromq\b|\b0mq\b"),
    ("Apache Pulsar", r"\b(?:apache\s+)?pulsar\b"),
    ("tRPC", r"\btrpc\b"),
    ("Socket.io", r"\bsocket\.io\b"),
    ("Serverless", r"\bserverless\b"),
    ("CQRS", r"\bcqrs\b"),
    ("Tornado", r"\btornado\s+(?:web|framework|python)\b"),
    ("Sanic", r"\bsanic\b"),
    ("Twisted", r"\btwisted\s+(?:python|framework)\b"),
    ("SOAP", r"\bsoap\s+api(?:s)?\b|\bsoap\s+web\s+services?\b"),
    ("Webhooks", r"\bwebhooks?\b"),
    ("SSE", r"\bserver[- ]sent\s+events?\b|\bsse\b"),
]

CLOUD: list[tuple[str, str]] = [
    ("AWS", r"\b(?:aws|amazon\s+web\s+services)\b"),
    ("Google Cloud", r"\b(?:gcp|google\s+cloud(?: platform)?)\b"),
    ("Microsoft Azure", r"\b(?:azure|microsoft\s+azure)\b"),
    ("Cloudflare", r"\bcloudflare(?:\s+workers)?\b"),
    ("Vercel", r"\bvercel\b"),
    ("Supabase", r"\bsupabase\b"),
    ("Docker", r"\bdocker\b"),
    ("Kubernetes", r"\b(?:kubernetes|k8s)\b"),
    ("Helm", r"\bhelm(?:\s+charts?)?\b"),
    ("Terraform", r"\bterraform\b"),
    ("Ansible", r"\bansible\b"),
    ("Pulumi", r"\bpulumi\b"),
    ("CloudFormation", r"\bcloudformation\b"),
    ("CI/CD", r"\bci\/cd\b|\bcontinuous\s+integration(?:\/continuous\s+deployment)?\b"),
    ("GitHub Actions", r"\bgithub\s+actions\b"),
    ("GitLab CI", r"\bgitlab\s+ci(?:\/cd)?\b"),
    ("Jenkins", r"\bjenkins\b"),
    ("ArgoCD", r"\bargo(?:\s*cd)?\b"),
    ("Prometheus", r"\bprometheus\b"),
    ("Grafana", r"\bgrafana\b"),
    ("Datadog", r"\bdatadog\b"),
    ("OpenTelemetry", r"\b(?:opentelemetry|otel)\b"),
    ("ELK Stack", r"\belk\s+stack\b|\belasticsearch,\s*logstash\b"),
    ("Nginx", r"\bnginx\b"),
    ("Envoy", r"\benvoy(?:\s+proxy)?\b"),
    ("Istio", r"\bistio\b"),
    ("Linux", r"\blinux\b"),
    ("Git", r"\bgit\b(?!\s*(?:up|out|down|off|along|rid|lost|got|get|ahead|a\s+grip))"),
    ("CircleCI", r"\bcircleci\b"),
    ("Tekton", r"\btekton\b"),
    ("Flux CD", r"\bflux\s*cd\b|\bfluxcd\b"),
    ("OpenShift", r"\bopenshift\b"),
    ("Nomad", r"\bhashicorp\s+nomad\b|\bnomad\s+cluster\b"),
    ("Consul", r"\b(?:hashicorp\s+)?consul\b"),
    ("Vault", r"\b(?:hashicorp\s+)?vault\b"),
    ("Packer", r"\b(?:hashicorp\s+)?packer\b"),
    ("Sentry", r"\bsentry(?:\.io)?\b"),
    ("Splunk", r"\bsplunk\b"),
    ("New Relic", r"\bnew\s*relic\b"),
    ("Dynatrace", r"\bdynatrace\b"),
    ("Jaeger", r"\bjaeger\s+(?:tracing)?\b"),
    ("Traefik", r"\btraefik\b"),
    ("HAProxy", r"\bhaproxy\b"),
    ("AWS Lambda", r"\b(?:aws\s+)?lambda\s+functions?\b|\baws\s+lambda\b"),
    ("CloudWatch", r"\b(?:aws\s+)?cloudwatch\b"),
    ("Heroku", r"\bheroku\b"),
    ("DigitalOcean", r"\bdigitalocean\b"),
    ("Netlify", r"\bnetlify\b"),
    ("Spinnaker", r"\bspinnaker\b"),
    ("Vagrant", r"\bvagrant\b"),
    ("Apache HTTP Server", r"\bapache\s+http\s+server\b|\bapache2\b"),
    ("Caddy", r"\bcaddy(?:\s+server)?\b"),
    ("Azure Functions", r"\bazure\s+functions\b"),
    ("Cloudflare Workers", r"\bcloudflare\s+workers\b"),
]

DATABASES: list[tuple[str, str]] = [
    ("PostgreSQL", r"\b(?:postgres|postgresql)\b"),
    ("MySQL", r"\bmysql\b"),
    ("SQLite", r"\bsqlite(?:\d)?\b"),
    ("MongoDB", r"\bmongodb\b"),
    ("DynamoDB", r"\bdynamodb\b"),
    ("Cassandra", r"\b(?:apache\s+)?cassandra\b"),
    ("ScyllaDB", r"\bscylladb\b|\bscylla\b"),
    ("Redis", r"\bredis\b"),
    ("Memcached", r"\bmemcached\b"),
    ("Elasticsearch", r"\belasticsearch\b"),
    ("OpenSearch", r"\bopensearch\b"),
    ("Pinecone", r"\bpinecone\b"),
    ("ChromaDB", r"\bchromadb\b|\bchroma\s+db\b"),
    ("Weaviate", r"\bweaviate\b"),
    ("Qdrant", r"\bqdrant\b"),
    ("Milvus", r"\bmilvus\b"),
    ("Prisma", r"\bprisma\b"),
    ("Drizzle ORM", r"\bdrizzle(?:\s*orm)?\b"),
    ("TypeORM", r"\btypeorm\b"),
    ("SQLAlchemy", r"\bsqlalchemy\b"),
    ("Alembic", r"\balembic\b"),
    ("MariaDB", r"\bmariadb\b"),
    ("Oracle Database", r"\boracle\s+(?:db|database|rdbms)\b"),
    ("Microsoft SQL Server", r"\b(?:mssql|sql\s+server)\b"),
    ("CockroachDB", r"\bcockroachdb\b|\bcockroach\s+db\b"),
    ("TiDB", r"\btidb\b"),
    ("Neo4j", r"\bneo4j\b"),
    ("ArangoDB", r"\barangodb\b"),
    ("CouchDB", r"\bcouchdb\b"),
    ("Couchbase", r"\bcouchbase\b"),
    ("FaunaDB", r"\bfaunadb\b"),
    ("RocksDB", r"\brocksdb\b"),
    ("DuckDB", r"\bduckdb\b"),
    ("Amazon Aurora", r"\b(?:amazon\s+|aws\s+)?aurora\b"),
    ("Amazon Redshift", r"\b(?:amazon\s+|aws\s+)?redshift\b"),
    ("Google Cloud Spanner", r"\b(?:google\s+)?cloud\s+spanner\b"),
    ("Cloud Firestore", r"\b(?:cloud\s+)?firestore\b"),
    ("Firebase Realtime Database", r"\bfirebase\s+(?:realtime\s+)?database\b"),
    ("Hibernate", r"\bhibernate(?:\s*orm)?\b"),
    ("Flyway", r"\bflyway\b"),
    ("Liquibase", r"\bliquibase\b"),
    ("Mongoose", r"\bmongoose\b"),
    ("Knex.js", r"\bknex(?:\.js)?\b"),
    ("Peewee", r"\bpeewee\s+orm\b|\bpeewee\b"),
    ("SurrealDB", r"\bsurrealdb\b"),
    ("Meilisearch", r"\bmeilisearch\b"),
]

AIML: list[tuple[str, str]] = [
    ("PyTorch", r"\bpytorch\b"),
    ("TensorFlow", r"\btensorflow\b"),
    ("Keras", r"\bkeras\b"),
    ("Scikit-Learn", r"\bscikit[- ]learn\b|\bsklearn\b"),
    ("XGBoost", r"\bxgboost\b"),
    ("Snowflake", r"\bsnowflake\b"),
    ("BigQuery", r"\bbigquery\b"),
    ("ClickHouse", r"\bclickhouse\b"),
    ("Databricks", r"\bdatabricks\b"),
    ("Apache Spark", r"\bapache\s+spark\b|\bpyspark\b"),
    ("PySpark", r"\bpyspark\b"),
    ("Apache Flink", r"\b(?:apache\s+)?flink\b"),
    ("Apache Airflow", r"\b(?:apache\s+)?airflow\b"),
    ("dbt", r"\bdbt(?:\s+(?:core|cloud|data|modeling))?\b|\bdata\s+build\s+tool\b"),
    ("Pandas", r"\bpandas\b"),
    ("NumPy", r"\bnumpy\b"),
    ("LLMs", r"\bllms?\b|\blarge\s+language\s+models?\b"),
    ("LangChain", r"\blangchain\b"),
    ("LlamaIndex", r"\bllamaindex\b|\bllama[- ]index\b"),
    ("OpenAI", r"\bopenai\b|\bgpt[- ](?:4|3\.5|4o)\b"),
    ("Anthropic Claude", r"\banthropic\b|\bclaude\s+(?:3|3\.5|opus|sonnet)\b"),
    ("Hugging Face", r"\bhugging\s*face\b|\bhuggingface\b"),
    ("NLP", r"\bnlp\b|\bnatural\s+language\s+processing\b"),
    ("Computer Vision", r"\bcomputer\s+vision\b|\bopencv\b"),
    ("RAG", r"\brag\b|\bretrieval[- ]augmented\s+generation\b"),
    ("LightGBM", r"\blightgbm\b"),
    ("CatBoost", r"\bcatboost\b"),
    ("SciPy", r"\bscipy\b"),
    ("Matplotlib", r"\bmatplotlib\b"),
    ("Seaborn", r"\bseaborn\b"),
    ("Polars", r"\bpolars\b"),
    ("Apache Beam", r"\bapache\s+beam\b"),
    ("Ray", r"\bray\s+(?:framework|core|tune|rllib|cluster)\b"),
    ("Kubeflow", r"\bkubeflow\b"),
    ("MLflow", r"\bmlflow\b"),
    ("Weights & Biases", r"\bweights\s*&\s*biases\b|\bwandb\b"),
    ("Deep Learning", r"\bdeep\s+learning\b"),
    ("Reinforcement Learning", r"\breinforcement\s+learning\b"),
    ("Generative AI", r"\bgenerative\s+ai\b|\bgenai\b"),
    ("Prompt Engineering", r"\bprompt\s+engineering\b"),
    ("Vector Search", r"\bvector\s+(?:search|database|index)\b"),
    ("Spacy", r"\bspacy\b"),
    ("NLTK", r"\bnltk\b"),
    ("Stable Diffusion", r"\bstable\s+diffusion\b"),
    ("vLLM", r"\bvllm\b"),
    ("Ollama", r"\bollama\b"),
    ("Fine-Tuning", r"\bfine[- ]tuning\b|\bfine[- ]tuned\b"),
    ("LoRA", r"\blora\b(?:\s+(?:fine[- ]tuning|adapters?))?"),
    ("Triton", r"\btriton\s+(?:inference|server)\b"),
    ("Embeddings", r"\bvector\s+embeddings?\b|\bembeddings?\b"),
    ("Semantic Search", r"\bsemantic\s+search\b"),
]

TESTING_SECURITY: list[tuple[str, str]] = [
    ("Jest", r"\bjest\b"),
    ("Vitest", r"\bvitest\b"),
    ("PyTest", r"\bpytest\b"),
    ("JUnit", r"\bjunit(?:\d)?\b"),
    ("Cypress", r"\bcypress\b"),
    ("Playwright", r"\bplaywright\b"),
    ("Selenium", r"\bselenium\b"),
    ("Unit Testing", r"\bunit\s+testing\b|\bunit\s+tests\b"),
    ("E2E Testing", r"\be2e(?:\s+testing|\s+tests)?\b|\bend[- ]to[- ]end\s+testing\b"),
    ("TDD", r"\btdd\b|\btest[- ]driven\s+development\b"),
    ("OAuth 2.0", r"\boauth(?:\s*2(?:\.0)?)?\b"),
    ("JWT", r"\bjwt\b|\bjson\s+web\s+tokens?\b"),
    ("Web Security", r"\bweb\s+security\b|\bapplication\s+security\b|\bappsec\b"),
    ("Zero Trust", r"\bzero\s+trust\b"),
    ("Mocha", r"\bmocha(?:\.js)?\b"),
    ("Chai", r"\bchai\b"),
    ("Jasmine", r"\bjasmine\b"),
    ("Karma", r"\bkarma\s+(?:test|runner)\b"),
    ("Testing Library", r"\btesting[- ]library\b|\breact\s+testing\s+library\b"),
    ("Puppeteer", r"\bpuppeteer\b"),
    ("Mockito", r"\bmockito\b"),
    ("BDD", r"\bbdd\b|\bbehavior[- ]driven\s+development\b"),
    ("Integration Testing", r"\bintegration\s+testing\b|\bintegration\s+tests\b"),
    ("Performance Testing", r"\bperformance\s+testing\b"),
    ("Load Testing", r"\bload\s+testing\b"),
    ("k6", r"\bk6(?:\s+load\s+testing)?\b"),
    ("Locust", r"\blocust\s+(?:load|testing)\b"),
    ("OWASP", r"\bowasp(?:\s+top\s+10)?\b"),
    ("SAML", r"\bsaml(?:\s*2(?:\.0)?)?\b"),
    ("OpenID Connect", r"\bopenid(?:\s+connect)?\b|\boidc\b"),
    ("RBAC", r"\brbac\b|\brole[- ]based\s+access\s+control\b"),
    ("Single Sign-On (SSO)", r"\bsso\b|\bsingle\s+sign[- ]on\b"),
    ("Cryptography", r"\bcryptography\b"),
    ("SSL/TLS", r"\b(?:ssl|tls)\b"),
    ("Pen Testing", r"\bpen(?:etration)?\s+testing\b"),
    ("SonarQube", r"\bsonarqube\b"),
    ("Snyk", r"\bsnyk\b"),
    ("Trivy", r"\btrivy\b"),
    ("IAM", r"\biam\b|\bidentity\s+(?:and\s+|&\s*)access\s+management\b"),
    ("Dependabot", r"\bdependabot\b"),
    ("SAST", r"\bsast\b|\bstatic\s+application\s+security\b"),
    ("DAST", r"\bdast\b|\bdynamic\s+application\s+security\b"),
    ("SOC 2", r"\bsoc\s*2\b"),
    ("HIPAA", r"\bhipaa\b"),
    ("GDPR", r"\bgdpr\b"),
]

CATEGORIES: dict[str, list[tuple[str, str]]] = {
    "languages": LANGUAGES,
    "frontend": FRONTEND,
    "backend": BACKEND,
    "cloud": CLOUD,
    "databases": DATABASES,
    "aiml": AIML,
    "testing_security": TESTING_SECURITY,
}

# Precompile all regex patterns for speed
COMPILED_CATEGORIES: dict[str, list[tuple[str, re.Pattern]]] = {
    cat_name: [(name, re.compile(pat, re.IGNORECASE)) for name, pat in items]
    for cat_name, items in CATEGORIES.items()
}

# Precompiled flat list for unified extraction
ALL_COMPILED_SKILLS: list[tuple[str, re.Pattern]] = [
    item for cat_list in COMPILED_CATEGORIES.values() for item in cat_list
]

TOTAL_SKILL_COUNT: int = len(ALL_COMPILED_SKILLS)


def _clean_text(text: str) -> str:
    """Preprocess text by unescaping HTML and replacing HTML tags with whitespace."""
    if not text:
        return ""
    # Unescape HTML entities (&amp;, &lt;, etc.)
    cleaned = html.unescape(text)
    # Replace block level breaks with spaces
    cleaned = re.sub(r"<(?:br|p|div|li|tr|h\d)[^>]*>", " ", cleaned, flags=re.IGNORECASE)
    # Strip remaining HTML tags
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    return cleaned


def extract_categorized_skills(text: str) -> dict[str, list[str]]:
    """
    Extract skills from text categorized into the 7 technical taxonomy categories:
    languages, frontend, backend, cloud, databases, aiml, testing_security.
    Returns deduplicated canonical skill names per category.
    """
    if not text or not isinstance(text, str):
        return {cat: [] for cat in CATEGORIES}

    cleaned = _clean_text(text)
    results: dict[str, list[str]] = {}

    for cat_name, compiled_list in COMPILED_CATEGORIES.items():
        found: list[str] = []
        for canonical_name, pattern in compiled_list:
            if pattern.search(cleaned):
                found.append(canonical_name)
        # Deduplicate preserving order
        results[cat_name] = list(dict.fromkeys(found))

    return results


def extract_skills_from_text(text: str) -> list[str]:
    """
    Extract deduplicated canonical skill names across all 7 categories from text.
    Handles HTML formatting, markdown, and plain text.
    """
    if not text or not isinstance(text, str):
        return []

    cleaned = _clean_text(text)
    found_skills: list[str] = []

    for canonical_name, pattern in ALL_COMPILED_SKILLS:
        if pattern.search(cleaned):
            found_skills.append(canonical_name)

    return list(dict.fromkeys(found_skills))
