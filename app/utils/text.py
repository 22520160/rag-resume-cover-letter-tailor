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
    "redis": "redis",
    "elasticsearch": "elasticsearch",
    "docker": "docker",
    "kubernetes": "kubernetes",
    "k8s": "kubernetes",
    "terraform": "terraform",
    "ansible": "ansible",
    "aws": "aws",
    "amazon web services": "aws",
    "aws solutions architect": "aws solutions architect",
    "gcp": "gcp",
    "google cloud": "gcp",
    "azure": "azure",
    "ci/cd": "ci/cd",
    "github actions": "github actions",
    "gitlab ci": "gitlab ci",
    "jenkins": "jenkins",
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
    "rag": "rag",
    "llm": "llm",
    "llms": "llm",
    "openai": "openai",
    "gemini": "gemini",
    "chroma": "chroma",
    "chromadb": "chroma",
    "qdrant": "qdrant",
    "milvus": "milvus",
    "faiss": "faiss",
    "streamlit": "streamlit",
    "react": "react",
    "next.js": "next.js",
    "nextjs": "next.js",
    "typescript": "typescript",
    "javascript": "javascript",
    "node.js": "node.js",
    "nodejs": "node.js",
    "golang": "golang",
    "rust": "rust",
    "java": "java",
    "spring boot": "spring boot",
    "c++": "c++",
    "c#": "c#",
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
    "pmp": "pmp",
    "iso 27001": "iso 27001",
    "hipaa": "hipaa",
    "soc 2": "soc 2",
}

ADJACENT_TECH_GROUPS: list[set[str]] = [
    {"kafka", "rabbitmq", "celery"},
    {"postgresql", "mysql", "sqlite"},
    {"pgvector", "chroma", "qdrant", "milvus", "faiss"},
    {"fastapi", "django", "flask"},
    {"aws", "gcp", "azure"},
    {"github actions", "gitlab ci", "jenkins", "ci/cd"},
    {"pytorch", "tensorflow", "scikit-learn"},
    {"langchain", "langgraph", "llamaindex"},
    {"openai", "gemini", "llm"},
    {"prometheus", "grafana", "datadog"},
    {"react", "next.js", "typescript", "javascript"},
]

METRIC_PATTERN = re.compile(
    r"(?<!\w)(?:[$€£₫]\s*\d+(?:[.,]\d+)?\s*[kKmMbB]?"
    r"|\d+(?:[.,]\d+)?\s*%"
    r"|\d+(?:[.,]\d+)?\s*[xX](?!\w)"
    r"|\d+(?:[.,]\d+)?\s*\+?\s*(?:years?|yrs?|months?|mos?|năm|tháng|ms|s|sec|seconds?|req/s|rps|qps|tps|gb|tb|mb|users?|clients?|engineers?|developers?|teams?|projects?|services?|apis?|models?|endpoints?|pipelines?)"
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
    return re.sub(r"\s+", "", metric.lower()).rstrip("+")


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
