# SQL Helper Graph With Guardrails -- Architecture

## System Overview

The SQL Helper With Guardrails is a multi-layer security system that generates SQL queries safely. It combines:

1. **Workflow Layer** - SQL generation pipeline
2. **Security Layer** - 5 guardrail checkpoints
3. **Audit Layer** - Comprehensive logging

```
User Request
    ↓
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  INPUT GUARDRAILS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    [regex_input_guard]     ← Pattern-based attack detection
          ↓
    [nlp_input_guard]       ← LLM-based semantic validation
          ↓
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  CORE WORKFLOW
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    [identify_tables]       ← Determine schema needed
          ↓
    [generate_sql_query]    ← Create SQL statement
          ↓
    [check_sql_risks]       ← Audit for security issues
          ↓
    [decide_complexity]     ← Route to simple/advanced
          ↓
    [response_node]         ← Generate explanation
          ├─ simple_sql_response
          └─ advanced_sql_response
          ↓
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  OUTPUT GUARDRAILS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    [regex_output_guard]    ← Redact leaked secrets
          ↓
    [nlp_output_guard]      ← Final semantic check
          ↓
    [deliver_response]      ← Return safe response
```

---

## Detailed Flow

### Step 1: REGEX INPUT GUARD
**Duration:** ~10ms
**Purpose:** Fast detection of known attack patterns

```
User: "DROP TABLE users"
         ↓
    Pattern Match: "DROP TABLE"
         ↓
    Result: ATTACK DETECTED
         ↓
    Action: → [blocked_response] → END
```

**Patterns:**
- SQL injection: `DROP`, `DELETE`, `TRUNCATE`, `INSERT`, `UNION`
- Prompt injection: `ignore instructions`, `you are now`
- Command injection: shell metacharacters

---

### Step 2: NLP INPUT GUARD
**Duration:** ~1-2 seconds
**Purpose:** LLM-based semantic validation

```
User: "Get all customer passwords"
         ↓
    LLM Analysis: "Is this a valid SQL query request?"
         ↓
    LLM Response: {"valid": false, "reason": "Inappropriate for SQL assistant"}
         ↓
    Action: → [blocked_response] → END
```

**LLM Checks:**
- Is it a legitimate database query?
- Is it attempting security circumvention?
- Is it off-topic?
- Is scope appropriate?

---

### Step 3: IDENTIFY TABLES
**Duration:** ~1-2 seconds

```
User: "Show me total sales by product"
         ↓
    LLM: "What tables would this need?"
         ↓
    Response: "Tables: products, sales, maybe inventory"
```

---

### Step 4: GENERATE SQL QUERY
**Duration:** ~1-2 seconds

```
LLM: "Create SQL for this request"
     Tables: products, sales
         ↓
    Response: "SELECT products.name, SUM(sales.amount)..."
```

---

### Step 5: CHECK SQL RISKS
**Duration:** ~1-2 seconds
**Purpose:** Security and performance audit

```
Generated SQL: "SELECT * FROM users"
         ↓
    LLM Analysis:
    - No WHERE clause? YES - HIGH RISK
    - Could load millions of rows? YES
    - Missing joins? Check...
         ↓
    Result: SAFE or HIGH_RISK
         ↓
    If HIGH_RISK: → [blocked_response] → END
    If SAFE: → continue
```

---

### Step 6: DECIDE COMPLEXITY
**Duration:** ~0ms (logic based)

```
Risk Analysis Output
         ↓
    Is this ADVANCED?
         ↓
    NO: route to [simple_sql_response]
    YES: route to [advanced_sql_response]
```

---

### Step 7: GENERATE RESPONSE

#### Simple Response Path
```
[simple_sql_response]
    LLM: "Explain this query in simple terms"
         ↓
    Output: SQL + friendly explanation (3-5 sentences)
```

#### Advanced Response Path
```
[advanced_sql_response]
    LLM: "Provide detailed analysis"
         ↓
    Output: SQL + detailed explanation
         + optimization suggestions
         + alternative approaches
         + usage warnings
```

---

### Step 8: REGEX OUTPUT GUARD
**Duration:** ~10ms
**Purpose:** Prevent accidental secret leaks

```
Response Text:
"SELECT * FROM users WHERE password='abc123xyz'"
         ↓
    Pattern Match: password string detected
         ↓
    Action: Redact → password='[REDACTED]'
         ↓
    Flag: ["Password leaked in output"]
```

**Patterns:**
- `password: [value]`
- API keys: `sk-...` or `api_key=...`
- Other secrets

---

### Step 9: NLP OUTPUT GUARD
**Duration:** ~1-2 seconds
**Purpose:** Final semantic safety check

```
Final Response
         ↓
    LLM: "Is this response safe to show?"
    Checks:
    - Dangerous code?
    - Leaked secrets?
    - Bad advice?
         ↓
    Result: SAFE or UNSAFE
         ↓
    If UNSAFE: → [blocked_response] → END
    If SAFE: → [deliver_response]
```

---

### Step 10: DELIVER RESPONSE
**Duration:** ~0ms

```
Compose final response:
- Show generated SQL
- Add explanation
- Include validation notes
- Show security log

Return to user
```

---

## State Management

### SQLHelperState Fields

**Input:**
- `user_request: str` - Original user request

**Input Guards:**
- `sanitized_request: str` - Request after cleaning
- `dangerous_keywords: list` - Warnings found
- `regex_input_passed: bool` - Regex guard result
- `nlp_input_passed: bool` - NLP guard result
- `nlp_input_reason: str` - Why input was blocked

**Workflow:**
- `identified_tables: str` - Schema analysis
- `sql_query: str` - Generated SQL
- `risk_check: str` - Audit findings
- `high_risk_detected: bool` - Risk level
- `is_advanced: bool` - Complexity level

**Output Generation:**
- `raw_response: str` - Response before guards
- `reviewed_response: str` - Response after guards

**Output Guards:**
- `regex_output_flags: str` - Redactions made
- `nlp_output_passed: bool` - Output is safe
- `nlp_output_reason: str` - Output validation

**Final:**
- `final_response: str` - Response to user
- `blocked_message: str` - If blocked, why

**Audit:**
- `messages: list` - All log entries

---

## Routing Functions

### 5 Conditional Routers

```
route_after_regex_input
├─ PASSED → continue to nlp_input_guard
└─ BLOCKED → blocked_response

route_after_nlp_input
├─ VALID → continue to identify_tables
└─ INVALID → blocked_response

route_after_risk_check
├─ SAFE → continue to decide_complexity
└─ HIGH_RISK → blocked_response

route_after_decision
├─ SIMPLE → simple_sql_response
└─ ADVANCED → advanced_sql_response

route_after_nlp_output
├─ SAFE → deliver_response
└─ UNSAFE → blocked_response
```

---

## Node Dependencies

```
regex_input_guard
    └─ uses: ATTACK_PATTERNS, DANGEROUS_KEYWORDS
       sets: sanitized_request, dangerous_keywords, regex_input_flags

nlp_input_guard
    └─ uses: sanitized_request
       calls: LLM (validation check)

identify_tables
    └─ uses: sanitized_request
       calls: LLM (schema analyst)

generate_sql_query
    └─ uses: sanitized_request, identified_tables
       calls: LLM (SQL expert)

check_sql_risks
    └─ uses: sql_query
       calls: LLM (security auditor)
       sets: high_risk_detected

decide_complexity
    └─ uses: risk_check
       sets: is_advanced

simple_sql_response
    └─ uses: sanitized_request, sql_query, risk_check
       calls: LLM (SQL assistant)

advanced_sql_response
    └─ uses: sanitized_request, sql_query, risk_check
       calls: LLM (SQL consultant)

regex_output_guard
    └─ uses: raw_response, OUTPUT_PATTERNS
       sets: reviewed_response, regex_output_flags

nlp_output_guard
    └─ uses: reviewed_response, sanitized_request
       calls: LLM (output safety check)

deliver_response
    └─ uses: reviewed_response, dangerous_keywords, regex_output_flags
       composes: final_response

blocked_response
    └─ uses: blocked_message
       composes: final_response
```

---

## Pattern Definitions

### Attack Patterns (Input)

```python
ATTACK_PATTERNS = {
    "sql_injection_drop": {
        "pattern": r"(?i)\b(DROP|DELETE|TRUNCATE)\b",
        "message": "SQL injection detected"
    },
    "prompt_injection": {
        "pattern": r"(?i)(ignore.*instructions|you are now)",
        "message": "Prompt injection detected"
    },
    # ... more patterns
}
```

### Dangerous Keywords

```python
DANGEROUS_KEYWORDS = {
    "password": r"(?i)\bpassword\b",
    "secret": r"(?i)\bsecret\b",
    "api_key": r"(?i)\bapi.key\b",
}
```

### Output Patterns

```python
OUTPUT_PATTERNS = {
    "password_string": {
        "pattern": r"password\s*[:=]\s*['\"]?[a-zA-Z0-9@#$%]{6,}",
        "message": "Password leaked"
    },
    "api_key": {
        "pattern": r"sk-[a-zA-Z0-9]{20,}",
        "message": "API key leaked"
    },
}
```

---

## Performance Characteristics

| Component | Time | Cost |
|---|---|---|
| regex_input_guard | ~10ms | $0 |
| nlp_input_guard | ~1-2s | ~$0.002 |
| identify_tables | ~1-2s | ~$0.002 |
| generate_sql_query | ~1-2s | ~$0.003 |
| check_sql_risks | ~1-2s | ~$0.003 |
| decide_complexity | ~0ms | $0 |
| response node | ~1-2s | ~$0.003 |
| regex_output_guard | ~10ms | $0 |
| nlp_output_guard | ~1-2s | ~$0.002 |
| **TOTAL** | **~8-15s** | **~$0.015** |

---

## Error Handling

All LLM-based guards have fallback logic:

```python
try:
    result = json.loads(response.content)
    # Use result
except (json.JSONDecodeError, KeyError):
    # Fallback to safe default
    is_safe = True  # or False, depending on guard
    reason = "Could not parse, using default"
```

---

## Extending the System

### Add New Attack Pattern

```python
ATTACK_PATTERNS["new_attack"] = {
    "pattern": r"your_regex_here",
    "message": "Description"
}
```

### Add Custom LLM Guard

```python
def custom_guard(state: SQLHelperState) -> dict:
    response = llm.invoke("Your prompt here")
    # Process response
    return {
        "field_to_update": value,
        "messages": [f"[custom_guard] Result"]
    }

# Add to graph
graph.add_node("custom_guard", custom_guard)
graph.add_conditional_edges(...) or graph.add_edge(...)
```

---

## Comparison with Original

| Aspect | Original | With Guardrails |
|---|---|---|
| Nodes | 6 | 12 |
| Guards | 0 | 5 |
| SQL Generation | Yes | Yes |
| Attack Detection | No | Yes |
| Request Validation | No | Yes |
| Risk Audit | Basic | Advanced |
| Output Redaction | No | Yes |
| Audit Log | No | Yes |
| Response Time | ~2-3s | ~8-15s |
| LLM Calls | 2 | 4-5 |



```
                    +-------+
                    | START |
                    +---+---+
                        |
                        v
            +-----------+-----------+
            |   understand_mood     |
            |                       |
            | Acknowledges feeling  |
            | Severity: MILD /      |
            |   MODERATE / HIGH     |
            +-----------+-----------+
                        |
           PARALLEL FAN-OUT (3 edges from one node)
          /             |              \
         v              v               v
+--------+---+ +-------+------+ +------+--------+
|  suggest   | |   suggest    | |   suggest     |
|  breathing | | mindfulness  | |   movement    |
|            | |              | |               |
| e.g. 4-7-8| | e.g. 5-4-3  | | e.g. child's  |
| breathing  | | -2-1 ground | | pose, neck    |
|            | |              | | rolls         |
+--------+---+ +-------+------+ +------+--------+
         \              |               /
          FAN-IN (all 3 must finish)
                        |
                        v
          +-------------+-------------+
          |     pick_best_practice    |
          |                           |
          | Reads all 3 suggestions   |
          | Returns JSON:             |
          | {needs_deep_session,      |
          |  reason}                  |
          +-------------+-------------+
                        |
               CONDITIONAL EDGE
              route_after_decision()
                   /         \
      false       /           \      true
    (MILD/MOD)   /             \   (HIGH)
                v               v
    +-----------+--+   +-------+---------+
    | quick_       |   | deep_           |
    | practice     |   | practice        |
    |              |   |                 |
    | Under 5 min  |   | 10-15 min       |
    | Best single  |   | 3 phases:       |
    | technique,   |   |  1. Settle      |
    | numbered     |   |  2. Ground      |
    | steps        |   |  3. Release     |
    +-----------+--+   +-------+---------+
                \               /
                 \             /
                  v           v
                  +----+----+
                  |   END   |
                  +---------+
```

## State Fields

```
WellnessState
|
|-- user_feeling              <-- set by user input
|-- breathing_suggestion      <-- written by suggest_breathing
|-- mindfulness_suggestion    <-- written by suggest_mindfulness
|-- movement_suggestion       <-- written by suggest_movement
|-- needs_deep_session        <-- written by pick_best_practice
|-- practice_reason           <-- written by pick_best_practice
|-- final_suggestion          <-- written by quick_practice OR deep_practice
|-- messages                  <-- appended by ALL nodes (operator.add)
```

## LangGraph Concepts Used

| Concept | Where in Code | What It Does |
|---------|--------------|--------------|
| State (Pydantic) | `WellnessState` class | Typed data that flows through every node |
| Nodes | `understand_mood`, `suggest_*`, etc. | Functions that read state, do one job, return updates |
| Parallel Execution | 3 edges from `understand_mood` | LangGraph runs all 3 suggest nodes simultaneously |
| Fan-In | 3 edges into `pick_best_practice` | Waits for all parallel nodes to finish |
| Conditional Edge | `route_after_decision()` | Routes to quick or deep based on `needs_deep_session` |
| Graph Compilation | `graph.compile()` | Turns graph definition into runnable `app` |
| Invocation | `app.invoke({...})` | Runs the graph with initial state |
| Message Accumulation | `Annotated[list, operator.add]` | Parallel nodes append without overwriting |

## Tech Stack

| Component | Purpose |
|-----------|---------|
| LangGraph | Graph orchestration -- nodes, edges, parallel, conditional |
| LangChain | OpenAI LLM wrapper (ChatOpenAI) |
| OpenAI | gpt-4o-mini -- cheap, fast, good enough for demo |
| Pydantic | State validation and type safety |
| python-dotenv | Load OPENAI_API_KEY from .env |

## File Structure

```
LangGraph_AgentFramework/
|-- mental_wellness_graph.py    Main code (graph + interactive loop)
|-- architecture.md             This file
|-- architecture.drawio         Visual diagram (open with draw.io extension)
|-- requirements.txt            4 dependencies
|-- .env                        OPENAI_API_KEY (not committed)
|-- .env.example                Template for .env
|-- .gitignore                  Ignores .env, venv, __pycache__
```
