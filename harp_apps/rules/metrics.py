from prometheus_client import Counter

RULES_FAILURES = Counter(
    "harp_rules_failures",
    "Count of rule scripts that failed, by endpoint, rule level and reason (error or timeout).",
    ["endpoint", "rule", "reason"],
)
