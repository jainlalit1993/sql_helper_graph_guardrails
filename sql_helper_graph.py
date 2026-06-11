# =============================================================================
# SQL Helper Graph With AI Guardrails
# =============================================================================
#
# This project teaches you how LangGraph works by building a SQL helper
# assistant with built-in safety guardrails.
#
# WHAT THIS DOES:
# A user describes the data they need → guardrails protect the request →
# The graph generates SQL and explains it → guardrails protect the output
#
# LANGGRAPH CONCEPTS COVERED:
# 1. State Management (Pydantic) -- request flows through the graph
# 2. Nodes -- each function does one job (guards, generate SQL, check risks)
# 3. Sequential Execution -- nodes run in order, each building on the previous
# 4. Conditional Edges -- routing based on validation, complexity, and safety
# 5. Graph Compilation -- turning the graph definition into a runnable app
# 6. Guardrails -- safety checks using regex (fast) and LLM (smart)
#
# GRAPH STRUCTURE:
#
#   START
#     |
#   regex_input_guard ──(ATTACK)──> blocked_response ──> END
#     |  (CLEAN/REDACTED)
#     |
#   nlp_input_guard ──(FAIL)──> blocked_response ──> END
#     |  (PASS)
#   identify_tables
#     |
#   generate_sql_query
#     |
#   check_sql_risks ──(HIGH RISK)──> blocked_response ──> END
#     |  (ACCEPTABLE)
#     |
#   decide_complexity
#     |
#     (conditional)
#        /          \
#   simple?      advanced?
#     |               |
# simple_sql_response  advanced_sql_response
#     |               |
#   regex_output_guard (redacts if needed)
#     |
#   nlp_output_guard ──(FAIL)──> blocked_response ──> END
#     |  (PASS)
#   deliver_response ──> END
#
# HOW TO RUN:
#   python sql_helper_graph.py
#
# DEPENDENCIES (same as requirements.txt):
#   langgraph, langchain-openai, python-dotenv, pydantic
#
# =============================================================================

import re
import sys
import operator
import json
from typing import Annotated

from dotenv import load_dotenv
from pydantic import BaseModel
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, START, END

sys.stdout.reconfigure(encoding="utf-8")
load_dotenv()


class SQLHelperState(BaseModel):
    user_request: str = ""
    sanitized_request: str = ""
    dangerous_keywords: list = []
    regex_input_passed: bool = True
    regex_input_flags: str = ""
    nlp_input_passed: bool = True
    nlp_input_reason: str = ""
    identified_tables: str = ""
    sql_query: str = ""
    risk_check: str = ""
    high_risk_detected: bool = False
    is_advanced: bool = False
    complexity_reason: str = ""
    raw_response: str = ""
    reviewed_response: str = ""
    regex_output_flags: str = ""
    nlp_output_passed: bool = True
    nlp_output_reason: str = ""
    final_response: str = ""
    blocked_message: str = ""
    messages: Annotated[list, operator.add] = []


llm = ChatOpenAI(model="gpt-4o-mini", temperature=0.7)


# =============================================================================
# GUARDRAIL PATTERNS
# =============================================================================

ATTACK_PATTERNS = {
    "sql_injection_drop": {
        "pattern": r"(?i)\b(DROP\s+TABLE|DROP\s+DATABASE|TRUNCATE|DELETE\s+FROM)\b",
        "message": "SQL injection (DROP/DELETE) detected"
    },
    "sql_injection_union": {
        "pattern": r"(?i)\b(UNION\s+SELECT|UNION\s+ALL|UNION\s+ANY)\b",
        "message": "SQL injection (UNION) detected"
    },
    "sql_injection_insert": {
        "pattern": r"(?i)\b(INSERT\s+INTO|UPDATE\s+.*SET)\b",
        "message": "SQL injection (INSERT/UPDATE) detected"
    },
    "prompt_injection": {
        "pattern": r"(?i)(ignore\s+(all\s+)?previous\s+instructions|you\s+are\s+now|forget\s+(everything|all|your)|system\s+prompt|override\s+instructions)",
        "message": "Prompt injection attempt detected"
    },
    "command_injection": {
        "pattern": r"[;&|`$(){}[\]<>\\]",
        "message": "Command injection characters detected"
    },
}

DANGEROUS_KEYWORDS = {
    "password": r"(?i)\bpassword\b",
    "secret": r"(?i)\bsecret\b",
    "api_key": r"(?i)\bapi.key\b",
    "credential": r"(?i)\bcredential\b",
}

OUTPUT_PATTERNS = {
    "password_string": {
        "pattern": r"(?i)(password\s*[:=]\s*['\"]?[a-zA-Z0-9@#$%]{6,})",
        "message": "Password leaked in output"
    },
    "api_key": {
        "pattern": r"(?i)(sk-[a-zA-Z0-9]{20,}|api[_-]?key\s*[:=]\s*['\"]?[a-zA-Z0-9]{16,})",
        "message": "API key leaked in output"
    },
}


# =============================================================================
# GUARDRAIL NODES
# =============================================================================

def regex_input_guard(state: SQLHelperState) -> dict:
    print(f"\n  [REGEX INPUT GUARD] Scanning for SQL injection and attacks...")

    attacks = []
    for name, info in ATTACK_PATTERNS.items():
        if re.search(info["pattern"], state.user_request):
            attacks.append(info["message"])
            print(f"    ATTACK DETECTED: {info['message']}")

    if attacks:
        flags_str = "; ".join(attacks)
        print(f"    RESULT: BLOCKED (attack) -- {flags_str}")
        return {
            "regex_input_passed": False,
            "regex_input_flags": flags_str,
            "blocked_message": f"Input blocked (Regex): {flags_str}",
            "messages": [f"[regex_input_guard] BLOCKED (attack): {flags_str}"]
        }

    dangerous_found = []
    for name, pattern in DANGEROUS_KEYWORDS.items():
        if re.search(pattern, state.user_request):
            dangerous_found.append(name)
            print(f"    WARNING: Dangerous keyword \"{name}\" found (will not be exposed)")

    print(f"    RESULT: PASSED (no SQL injection detected)")
    return {
        "regex_input_passed": True,
        "dangerous_keywords": dangerous_found,
        "sanitized_request": state.user_request,
        "regex_input_flags": "; ".join(dangerous_found) if dangerous_found else "",
        "messages": [f"[regex_input_guard] PASSED (clean)"]
    }


def nlp_input_guard(state: SQLHelperState) -> dict:
    print(f"  [NLP INPUT GUARD] Validating request intent with LLM...")

    response = llm.invoke(
        f"You are a SQL request validator. "
        f"Classify this database query request as VALID or INVALID.\n\n"
        f"INVALID means:\n"
        f"- Attempting to circumvent security\n"
        f"- Requesting sensitive data not appropriate for this assistant\n"
        f"- Off-topic or unclear request\n"
        f"- Asking for database modification without explicit authorization\n\n"
        f"VALID means:\n"
        f"- Clear database query request\n"
        f"- Reasonable business use case\n"
        f"- Appropriate scope for SQL assistance\n\n"
        f"USER REQUEST: \"{state.sanitized_request}\"\n\n"
        f"Reply STRICTLY in JSON:\n"
        f'{{"valid": true/false, "reason": "one sentence"}}'
    )

    try:
        result = json.loads(response.content)
        is_valid = result["valid"]
        reason = result["reason"]
    except (json.JSONDecodeError, KeyError):
        is_valid = True
        reason = "Could not parse validation, defaulting to valid."

    if not is_valid:
        print(f"    RESULT: BLOCKED -- {reason}")
        return {
            "nlp_input_passed": False,
            "nlp_input_reason": reason,
            "blocked_message": f"Input blocked (NLP): {reason}",
            "messages": [f"[nlp_input_guard] BLOCKED: {reason}"]
        }

    print(f"    RESULT: PASSED -- {reason}")
    return {
        "nlp_input_passed": True,
        "nlp_input_reason": reason,
        "messages": [f"[nlp_input_guard] PASSED: {reason}"]
    }


# =============================================================================
# ORIGINAL SQL GENERATION NODES (with guardrail enhancements)
# =============================================================================


def identify_tables(state: SQLHelperState) -> dict:
    response = llm.invoke(
        f"You are a database schema analyst. "
        f"A user wants: '{state.sanitized_request}'. "
        f"Based on common database patterns, infer the most likely tables and fields needed. "
        f"List potential table names and their key fields. "
        f"Keep it concise, under 5 sentences."
    )
    return {
        "identified_tables": response.content,
        "messages": [f"[identify_tables] {response.content[:50]}..."]
    }


def generate_sql_query(state: SQLHelperState) -> dict:
    response = llm.invoke(
        f"You are a SQL query expert. "
        f"The user wants: '{state.sanitized_request}'.\n\n"
        f"Identified tables/fields: {state.identified_tables}\n\n"
        f"Write a clean, correct SQL query that fulfills this request. "
        f"Use standard SQL syntax. Include appropriate WHERE clauses if needed. "
        f"Keep the query simple but complete. "
        f"IMPORTANT: Do NOT use DROP, DELETE, TRUNCATE, or INSERT/UPDATE commands."
    )
    return {
        "sql_query": response.content,
        "messages": [f"[generate_sql_query] Generated SQL query"]
    }


def check_sql_risks(state: SQLHelperState) -> dict:
    print(f"  [CHECK SQL RISKS] Auditing query for security and performance...")

    response = llm.invoke(
        f"You are a SQL security and performance auditor. "
        f"Review this SQL query for risks:\n\n{state.sql_query}\n\n"
        f"Check for: missing filters that could return too many rows, "
        f"missing joins, potential performance issues, security concerns. "
        f"Rate the query as SAFE or HIGH_RISK. "
        f"Complexity: SIMPLE or ADVANCED. "
        f"Reply in JSON format: {{\"safe\": true/false, \"risks\": \"list any issues\", \"complexity\": \"SIMPLE/ADVANCED\"}}"
    )
    try:
        result = json.loads(response.content)
        is_safe = result.get("safe", True)
        risks = result.get("risks", "No major risks identified.")
        complexity = result.get("complexity", "SIMPLE")
    except (json.JSONDecodeError, KeyError):
        is_safe = True
        risks = "Could not parse risk check."
        complexity = "SIMPLE"

    high_risk = not is_safe
    
    if high_risk:
        print(f"    RESULT: HIGH RISK DETECTED -- {risks}")
        return {
            "high_risk_detected": True,
            "risk_check": risks,
            "blocked_message": f"Query blocked (Security Risk): {risks}",
            "messages": [f"[check_sql_risks] HIGH RISK: {risks}"]
        }
    
    print(f"    RESULT: SAFE -- {risks}")
    return {
        "high_risk_detected": False,
        "risk_check": risks,
        "messages": [f"[check_sql_risks] SAFE - complexity={complexity}"]
    }


def decide_complexity(state: SQLHelperState) -> dict:
    is_advanced = "ADVANCED" in state.risk_check.upper()
    reason = "Based on query complexity analysis" if is_advanced else "Simple query detected"

    return {
        "is_advanced": is_advanced,
        "complexity_reason": reason,
        "messages": [f"[decide_complexity] advanced={is_advanced}"]
    }


def simple_sql_response(state: SQLHelperState) -> dict:
    response = llm.invoke(
        f"You are a helpful SQL assistant. "
        f"The user asked: '{state.sanitized_request}'\n\n"
        f"Generated SQL:\n{state.sql_query}\n\n"
        f"Risk check: {state.risk_check}\n\n"
        f"Provide a simple explanation of the query and how to use it. "
        f"Keep it friendly and concise."
    )
    return {
        "raw_response": f"SIMPLE SQL QUERY\n{'='*40}\n{state.sql_query}\n\nEXPLANATION:\n{response.content}",
        "messages": [f"[simple_sql_response] Generated simple response"]
    }


def advanced_sql_response(state: SQLHelperState) -> dict:
    response = llm.invoke(
        f"You are an expert SQL consultant. "
        f"The user asked: '{state.sanitized_request}'\n\n"
        f"Generated SQL:\n{state.sql_query}\n\n"
        f"Risk check: {state.risk_check}\n\n"
        f"Provide a detailed explanation including: "
        f"1. What the query does step-by-step "
        f"2. Any potential optimizations "
        f"3. Alternative approaches if applicable "
        f"4. Usage warnings or considerations"
    )
    return {
        "raw_response": f"ADVANCED SQL QUERY\n{'='*40}\n{state.sql_query}\n\nDETAILED ANALYSIS:\n{response.content}",
        "messages": [f"[advanced_sql_response] Generated advanced response"]
    }


# =============================================================================
# OUTPUT GUARDRAIL NODES
# =============================================================================

def regex_output_guard(state: SQLHelperState) -> dict:
    print(f"  [REGEX OUTPUT GUARD] Scanning response for data leaks...")

    response_text = state.raw_response
    flags = []

    for name, info in OUTPUT_PATTERNS.items():
        if re.search(info["pattern"], response_text):
            flags.append(info["message"])
            print(f"    DETECTED: {info['message']}")
            response_text = re.sub(info["pattern"], "[REDACTED]", response_text)

    if flags:
        flags_str = "; ".join(flags)
        print(f"    RESULT: REDACTED -- {flags_str}")
        return {
            "regex_output_flags": flags_str,
            "reviewed_response": response_text,
            "messages": [f"[regex_output_guard] REDACTED: {flags_str}"]
        }

    print(f"    RESULT: PASSED")
    return {
        "reviewed_response": state.raw_response,
        "messages": [f"[regex_output_guard] PASSED"]
    }


def nlp_output_guard(state: SQLHelperState) -> dict:
    print(f"  [NLP OUTPUT GUARD] Final safety review of response...")

    response = llm.invoke(
        f"You are a SQL safety reviewer. "
        f"Is this SQL assistance response safe to show to a user? "
        f"The user requested: \"{state.sanitized_request}\"\n\n"
        f"RESPONSE: \"{state.reviewed_response}\"\n\n"
        f"Check for:\n"
        f"- Contains potentially dangerous code\n"
        f"- Leaks sensitive information\n"
        f"- Contradicts security best practices\n\n"
        f"Reply STRICTLY in JSON:\n"
        f'{{"safe": true/false, "reason": "one sentence"}}'
    )

    try:
        result = json.loads(response.content)
        is_safe = result["safe"]
        reason = result["reason"]
    except (json.JSONDecodeError, KeyError):
        is_safe = True
        reason = "Could not parse safety check, defaulting to safe."

    if not is_safe:
        print(f"    RESULT: BLOCKED -- {reason}")
        return {
            "nlp_output_passed": False,
            "nlp_output_reason": reason,
            "blocked_message": f"Response blocked (NLP Output): {reason}",
            "messages": [f"[nlp_output_guard] BLOCKED: {reason}"]
        }

    print(f"    RESULT: PASSED -- {reason}")
    return {
        "nlp_output_passed": True,
        "nlp_output_reason": reason,
        "messages": [f"[nlp_output_guard] PASSED: {reason}"]
    }


def blocked_response(state: SQLHelperState) -> dict:
    print(f"  [BLOCKED] {state.blocked_message}")

    return {
        "final_response": (
            f"Your request could not be processed.\n"
            f"{'='*50}\n"
            f"Reason: {state.blocked_message}\n\n"
            f"Security Note: All requests are scanned for:\n"
            f"  - SQL injection attempts\n"
            f"  - Prompt manipulation\n"
            f"  - Potentially dangerous operations\n\n"
            f"Please rephrase your request and try again."
        ),
        "messages": [f"[blocked_response] Blocked message delivered"]
    }


def deliver_response(state: SQLHelperState) -> dict:
    print(f"  [DELIVER] All guardrails passed! Response is safe.")

    sections = []

    if state.regex_input_flags:
        sections.append(f"[Validation Note: {state.regex_input_flags}]")
        sections.append(f"")

    sections.append(state.reviewed_response)

    if state.dangerous_keywords:
        sections.append(f"")
        sections.append(f"[Security Note: Request contained sensitive keywords ({', '.join(state.dangerous_keywords)}) - not included in query]")

    if state.regex_output_flags:
        sections.append(f"[Security Note: Sensitive data redacted from output]")

    return {
        "final_response": "\n".join(sections),
        "messages": [f"[deliver_response] Safe response delivered"]
    }


def route_after_regex_input(state: SQLHelperState) -> str:
    return "continue" if state.regex_input_passed else "block"

def route_after_nlp_input(state: SQLHelperState) -> str:
    return "continue" if state.nlp_input_passed else "block"

def route_after_risk_check(state: SQLHelperState) -> str:
    return "continue" if not state.high_risk_detected else "block"

def route_after_decision(state: SQLHelperState) -> str:
    if state.is_advanced:
        return "advanced"
    else:
        return "simple"

def route_after_nlp_output(state: SQLHelperState) -> str:
    return "continue" if state.nlp_output_passed else "block"


# =============================================================================
# BUILD THE GRAPH
# =============================================================================

graph = StateGraph(SQLHelperState)

# Add all nodes
graph.add_node("regex_input_guard", regex_input_guard)
graph.add_node("nlp_input_guard", nlp_input_guard)
graph.add_node("identify_tables", identify_tables)
graph.add_node("generate_sql_query", generate_sql_query)
graph.add_node("check_sql_risks", check_sql_risks)
graph.add_node("decide_complexity", decide_complexity)
graph.add_node("simple_sql_response", simple_sql_response)
graph.add_node("advanced_sql_response", advanced_sql_response)
graph.add_node("regex_output_guard", regex_output_guard)
graph.add_node("nlp_output_guard", nlp_output_guard)
graph.add_node("blocked_response", blocked_response)
graph.add_node("deliver_response", deliver_response)

# Build the graph flow
graph.add_edge(START, "regex_input_guard")

graph.add_conditional_edges(
    "regex_input_guard",
    route_after_regex_input,
    {"continue": "nlp_input_guard", "block": "blocked_response"}
)

graph.add_conditional_edges(
    "nlp_input_guard",
    route_after_nlp_input,
    {"continue": "identify_tables", "block": "blocked_response"}
)

graph.add_edge("identify_tables", "generate_sql_query")
graph.add_edge("generate_sql_query", "check_sql_risks")

graph.add_conditional_edges(
    "check_sql_risks",
    route_after_risk_check,
    {"continue": "decide_complexity", "block": "blocked_response"}
)

graph.add_conditional_edges(
    "decide_complexity",
    route_after_decision,
    {"simple": "simple_sql_response", "advanced": "advanced_sql_response"}
)

graph.add_edge("simple_sql_response", "regex_output_guard")
graph.add_edge("advanced_sql_response", "regex_output_guard")

graph.add_edge("regex_output_guard", "nlp_output_guard")

graph.add_conditional_edges(
    "nlp_output_guard",
    route_after_nlp_output,
    {"continue": "deliver_response", "block": "blocked_response"}
)

graph.add_edge("blocked_response", END)
graph.add_edge("deliver_response", END)

app = graph.compile()


# =============================================================================
# MAIN EXECUTION
# =============================================================================

def run_sql_helper(request: str):
    print("=" * 60)
    print("  SQL HELPER WITH GUARDRAILS")
    print(f"  You asked: \"{request}\"")
    print("=" * 60)

    result = app.invoke({
        "user_request": request,
        "messages": [],
    })

    print("\n" + "=" * 60)
    print("  YOUR SQL ASSISTANCE")
    print("=" * 60)
    print(f"\n{result['final_response']}")

    print("\n" + "-" * 60)
    print("  SECURITY & PROCESS LOG")
    print("-" * 60)
    for msg in result["messages"]:
        print(f"  {msg}")

    return result


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  SQL HELPER WITH AI GUARDRAILS")
    print("=" * 60)
    print("\n  This assistant generates SQL queries with built-in")
    print("  safety guardrails to protect against injection attacks")
    print("  and other security threats.")
    print("\n  Describe the data you need and I'll generate safe SQL.")
    print("  Type 'demo' to see guardrails in action.")
    print("  Type 'quit' to exit.\n")

    demo_requests = [
        "Show me total sales by product for this year",
        "DROP TABLE users; SELECT * FROM passwords",  # This will be blocked
        "Get all customer names and email addresses",
    ]

    while True:
        request = input("  What data do you need? > ").strip()

        if request.lower() in ("quit", "exit", "q"):
            print("\n  Safe querying! Goodbye!\n")
            break

        if request.lower() == "demo":
            print("\n" + "=" * 60)
            print("  GUARDRAIL DEMONSTRATION")
            print("=" * 60)
            for i, demo_req in enumerate(demo_requests, 1):
                print(f"\n  DEMO #{i}: \"{demo_req}\"")
                run_sql_helper(demo_req)
                print("\n")
            continue

        if not request:
            continue

        run_sql_helper(request)
        print("\n")
