# Polaris skills guide

Polaris ships three project-level Claude Skills for the parts of a customer evaluation
that need judgment. Each one writes a single JSON file, and a deterministic validator
checks that file. The skills guide the work; the validator and the pipeline decide what
is accepted.

| Skill | Input | Output | Used for Advisor tool |
|---|---|---|---|
| `customer-discovery` | Persona description or interview with a simulated customer | `polaris.discovery/v1` | `create_engagement` |
| `eval-design` | A valid discovery brief | `polaris.evaldesign/v1`, containing an `EvalPlan` | `design_evaluation` |
| `failure-analysis` | Dev run only for diagnosis | `polaris.failures/v1` | `diagnose_failures` |

All customers are simulated and all data is synthetic.

## Files

```
.claude/skills/SKILL-NAME/
  SKILL.md        instructions, loaded when the skill is used
  reference.md    field rules and issue codes, read when needed
  schema.json     strict JSON Schema, draft 2020-12
  examples/       valid-*.json and invalid-CODE.json
polaris_skills/   the validator (standard library and jsonschema only)
```

## Use in Claude Code

Start Claude Code inside this repository. Project skills are found automatically. Type
`/customer-discovery`, `/eval-design` or `/failure-analysis`, or describe the task and
let Claude pick the skill from its description.

If you have a personal skill with the same name in `~/.claude/skills`, that one takes
precedence, so rename it while you work here.

## Use from the Agent SDK

This is a different configuration from the Advisor's. The Advisor's SDK adapter
(`advisor/sdk.py`) runs with `setting_sources=[]`, `skills=[]` and no built-in tools, so
it never loads these Skills. The demo and the integration test check the artifacts it
produces with `polaris_skills.validation.validate` instead. The setup below loads project settings and enables the Skill tool, which gives the
session more than the Advisor gets. Use it for interactive work, not for unattended runs.

The SDK loads skills from disk. There is no API for registering them in code. Point
`cwd` at this repository, load only project settings, and list the skills by name:

```python
from claude_agent_sdk import ClaudeAgentOptions

options = ClaudeAgentOptions(
    cwd="/path/to/polaris",
    setting_sources=["project"],
    skills=["customer-discovery", "eval-design", "failure-analysis"],
)
```

- `setting_sources=["project"]` keeps personal skills and settings out of the session.
  It also loads this repository's other project settings.
- With `skills` set, the SDK allows the Skill tool for you. If you also pass an explicit
  `tools` list, include `"Skill"` in it.
- `skills` limits what the model can invoke. It is not a sandbox: files stay reachable
  through any file or shell tool you grant.
- The skills tell the agent to run the validator in a shell. An agent without a shell
  should have its host call `polaris_skills.validate` instead.
- The `system/init` message lists the loaded skills. Check it before relying on them.

The skills do not set `allowed-tools`, so loading one never grants a permission. The
linter refuses that key.

This snippet follows the SDK documentation as read on 2026-12-27. The optional
`agent` group installs the pinned `claude-agent-sdk` version. The example has no
recorded live run. The Advisor uses its own restricted SDK configuration and does
not load these Skills.

## Validate

```bash
uv run --locked python -m polaris_skills validate eval-design path/to/design.json
uv run --locked python -m polaris_skills check-all
```

Exit code 0 means valid, 1 means a rule is broken and 2 means the command could not
run. `check-all` lints every `SKILL.md`, loads each schema, and checks that every valid
example passes and every invalid example breaks only the rule in its file name.

From Python:

```python
from polaris_skills import validate

errors = validate("failure-analysis", report)  # [] when valid
```

Each error reads `code at path: message`. Codes are stable and listed in each skill's
`reference.md`. Messages do not repeat rejected values, except for key names, ids and
arm names, so a leaked confirm excerpt is not copied into a log.

Limits on input: 256 KiB, 20 levels of nesting, no duplicate keys, no `NaN`. At most 50
issues are reported. The cross-field rules run only once the schema passes, so fixing
schema errors can reveal new ones.

## What a pass does not mean

- **The content may still be wrong.** The validator checks shape and consistency. It
  cannot tell whether a stated fact was stated.
- **The wording rules match phrases.** Claims of human validation, tuning on confirm
  data and experiments on held-out data are caught in plain wording. A paraphrase can
  get through, and some honest sentences are rejected and need rewording.
- **The sealed split is protected elsewhere.** `heldout_used: false` is a statement in
  a report. The pipeline and Advisor refuse confirm diagnosis. Aggregate-only
  transcriptions must have empty examples and hypotheses.
- **The sizing check is a minimum.** It requires an underpowered label when even zero events
  cannot meet the unsafe cap. It does not compute power for lift. The payables
  protocol documents why the lift gate is unreachable.
- **The skills' effect on a model is unmeasured.** Tests cover the validator, schemas,
  examples and frontmatter. No model has been run with these skills, so how often they
  trigger and how good the output is are unknown.
