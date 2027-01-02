import hashlib
import math
import re
from typing import Iterable

TECH_ALIASES: dict[str, str] = {
    "python": "python",
    "py": "python",
    "fastapi": "fastapi",
    "django": "django",
    "flask": "flask",
    "pydantic": "pydantic",
    "sql": "sql",
    "postgresql": "postgresql",
    "postgres": "postgresql",
    "pgvector": "pgvector",
    "mysql": "mysql",
    "sqlite": "sqlite",
    "mongodb": "mongodb",
    "supabase": "supabase",
    "firebase": "firebase",
    "oracle": "oracle",
    "mssql": "mssql",
    "sql server": "mssql",
    "dynamodb": "dynamodb",
    "neo4j": "neo4j",
    "redis": "redis",
    "elasticsearch": "elasticsearch",
    "opensearch": "opensearch",
    "docker": "docker",
    "kubernetes": "kubernetes",
    "k8s": "kubernetes",
    "helm": "helm",
    "terraform": "terraform",
    "ansible": "ansible",
    "nginx": "nginx",
    "aws": "aws",
    "amazon web services": "aws",
    "aws solutions architect": "aws solutions architect",
    "aws s3": "aws s3",
    "aws lambda": "aws lambda",
    "ec2": "ec2",
    "eks": "eks",
    "ecs": "ecs",
    "gcp": "gcp",
    "google cloud": "gcp",
    "azure": "azure",
    "vercel": "vercel",
    "cloudflare": "cloudflare",
    "ci/cd": "ci/cd",
    "github actions": "github actions",
    "gitlab ci": "gitlab ci",
    "jenkins": "jenkins",
    "argocd": "argocd",
    "argo cd": "argocd",
    "kafka": "kafka",
    "apache kafka": "kafka",
    "rabbitmq": "rabbitmq",
    "celery": "celery",
    "airflow": "airflow",
    "apache airflow": "airflow",
    "spark": "spark",
    "apache spark": "spark",
    "dbt": "dbt",
    "snowflake": "snowflake",
    "bigquery": "bigquery",
    "pytorch": "pytorch",
    "tensorflow": "tensorflow",
    "scikit-learn": "scikit-learn",
    "sklearn": "scikit-learn",
    "hugging face": "hugging face",
    "huggingface": "hugging face",
    "langchain": "langchain",
    "langgraph": "langgraph",
    "llamaindex": "llamaindex",
    "crewai": "crewai",
    "autogen": "autogen",
    "ollama": "ollama",
    "litellm": "litellm",
    "anthropic": "anthropic",
    "claude": "claude",
    "deepseek": "deepseek",
    "rag": "rag",
    "llm": "llm",
    "llms": "llm",
    "openai": "openai",
    "gemini": "gemini",
    "chroma": "chroma",
    "chromadb": "chroma",
    "qdrant": "qdrant",
    "milvus": "milvus",
    "pinecone": "pinecone",
    "weaviate": "weaviate",
    "faiss": "faiss",
    "streamlit": "streamlit",
    "react": "react",
    "next.js": "next.js",
    "nextjs": "next.js",
    "vue": "vue",
    "vue.js": "vue",
    "vuejs": "vue",
    "angular": "angular",
    "svelte": "svelte",
    "tailwind": "tailwind",
    "tailwindcss": "tailwind",
    "typescript": "typescript",
    "javascript": "javascript",
    "node.js": "node.js",
    "nodejs": "node.js",
    "express": "express",
    "express.js": "express",
    "nestjs": "nestjs",
    "prisma": "prisma",
    "sqlalchemy": "sqlalchemy",
    "golang": "golang",
    "rust": "rust",
    "java": "java",
    "spring boot": "spring boot",
    "c++": "c++",
    "c#": "c#",
    ".net": ".net",
    "asp.net": ".net",
    "graphql": "graphql",
    "grpc": "grpc",
    "rest": "rest",
    "restful": "rest",
    "linux": "linux",
    "git": "git",
    "prometheus": "prometheus",
    "grafana": "grafana",
    "datadog": "datadog",
    "mlflow": "mlflow",
    "ray": "ray",
    "vllm": "vllm",
    "triton": "triton",
    "onnx": "onnx",
    "scala": "scala",
    "ruby": "ruby",
    "rails": "rails",
    "php": "php",
    "laravel": "laravel",
    "swift": "swift",
    "kotlin": "kotlin",
    "flutter": "flutter",
    "tableau": "tableau",
    "power bi": "power bi",
    "sap": "sap",
    "salesforce": "salesforce",
    "solidity": "solidity",
    "web3": "web3",
    "cka": "cka",
    "ckad": "ckad",
    "cks": "cks",
    "az-900": "az-900",
    "az-104": "az-104",
    "ielts": "ielts",
    "toeic": "toeic",
    "pmp": "pmp",
    "iso 27001": "iso 27001",
    "hipaa": "hipaa",
    "soc 2": "soc 2",
}

ADJACENT_TECH_GROUPS: list[set[str]] = [
    {"kafka", "rabbitmq", "celery"},
    {"postgresql", "mysql", "sqlite", "supabase", "oracle", "mssql"},
    {"pgvector", "chroma", "qdrant", "milvus", "pinecone", "weaviate", "faiss"},
    {"fastapi", "django", "flask", "express", "nestjs"},
    {"aws", "gcp", "azure"},
    {"github actions", "gitlab ci", "jenkins", "ci/cd", "argocd"},
    {"pytorch", "tensorflow", "scikit-learn"},
    {"langchain", "langgraph", "llamaindex", "crewai", "autogen"},
    {"openai", "gemini", "deepseek", "anthropic", "claude", "ollama", "llm"},
    {"prometheus", "grafana", "datadog"},
    {"react", "next.js", "vue", "angular", "svelte", "typescript", "javascript"},
]

METRIC_PATTERN = re.compile(
    r"(?<!\w)(?:[$€£₫]\s*\d{1,3}(?:[.,]\d{3})*(?:[.,]\d+)?\s*[kKmMbB]?"
    r"|\d+(?:[.,]\d+)?\s*/\s*\d+(?:[.,]\d+)?"
    r"|\d{1,3}(?:[.,]\d{3})*(?:[.,]\d+)?\s*%"
    r"|\d+(?:[.,]\d+)?\s*[xX](?!\w)"
    r"|\d{1,3}(?:[.,]\d{3})*(?:[.,]\d+)?\s*\+?\s*(?:years?|yrs?|months?|mos?|năm|tháng|ms|s|sec|seconds?|req/s|rps|qps|tps|gb|tb|mb|queries(?:/day)?|requests(?:/day)?|users?|clients?|engineers?|developers?|teams?|projects?|services?|apis?|models?|endpoints?|pipelines?|người\s+dùng|khách\s+hàng|thành\s+viên|dự\s+án|truy\s+vấn|lượt|yêu\s+cầu|mô\s+hình|tài\s+liệu|triệu|tỷ|nghìn)"
    r"|\d+(?:[.,]\d+)?\s*[kKmMbB]\+?(?!\w))",
    re.IGNORECASE,
)

YEAR_PATTERN = re.compile(r"\b(?:19[89]\d|20[0-3]\d)\b")
TOKEN_PATTERN = re.compile(r"[a-zA-Z0-9À-ỹ+#./-]+")


def tokenize(text: str) -> list[str]:
    return [tok.lower() for tok in TOKEN_PATTERN.findall(text)]


def normalize_tech(term: str) -> str:
    cleaned = re.sub(r"\s+", " ", term.strip().lower())
    return TECH_ALIASES.get(cleaned, cleaned)


def extract_entities(text: str) -> list[str]:
    lowered = text.lower()
    found: list[str] = []
    seen: set[str] = set()
    # Sort longer aliases first to avoid partial matches
    for alias in sorted(TECH_ALIASES.keys(), key=len, reverse=True):
        pattern = r"(?<![a-z0-9_])" + re.escape(alias) + r"(?![a-z0-9_])"
        if re.search(pattern, lowered):
            canonical = TECH_ALIASES[alias]
            if canonical not in seen:
                seen.add(canonical)
                found.append(canonical)
    return found


def extract_metrics(text: str) -> list[str]:
    matches = [re.sub(r"\s+", " ", m.group(0).strip()) for m in METRIC_PATTERN.finditer(text)]
    seen: set[str] = set()
    out: list[str] = []
    for m in matches:
        key = m.lower()
        if key not in seen:
            seen.add(key)
            out.append(m)
    return out


def extract_years(text: str) -> list[str]:
    return sorted(set(YEAR_PATTERN.findall(text)))


def normalize_number_token(metric: str) -> str:
    compact = re.sub(r"\s+", "", metric.lower()).rstrip("+")
    # Normalize thousand separators like 15,000 or 10.000 -> 15000 / 10000
    compact = re.sub(r"(?<=\d)[,.](?=\d{3}(?!\d))", "", compact)
    return compact


def are_adjacent_entities(a: str, b: str) -> bool:
    na, nb = normalize_tech(a), normalize_tech(b)
    if na == nb:
        return False
    return any(na in group and nb in group for group in ADJACENT_TECH_GROUPS)


def deterministic_hash_embedding(text: str, dim: int = 768) -> list[float]:
    """Deterministic unit-norm bag-of-tokens/ngrams embedding for mock/offline mode."""
    vec = [0.0] * dim
    tokens = tokenize(text)
    if not tokens:
        return vec
    features: list[str] = list(tokens)
    features.extend(extract_entities(text))
    for i in range(len(tokens) - 1):
        features.append(f"{tokens[i]}_{tokens[i+1]}")
    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "big") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]
    return vec


def cosine_similarity(a: Iterable[float], b: Iterable[float]) -> float:
    dot = 0.0
    na = 0.0
    nb = 0.0
    for x, y in zip(a, b):
        dot += x * y
        na += x * x
        nb += y * y
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (math.sqrt(na) * math.sqrt(nb))
