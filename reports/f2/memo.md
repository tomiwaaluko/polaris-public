# Polaris decision memo · Synthetic WardGate evaluation

## NOT RUN

No recommendation. Development results are development-only.

- The independent human label audit and Stage B freeze are pending.

## Run record

- **Stage A:** cc67a2d
- **Stage B:** Pending
- **Fixture:** ab5ac8f3569b29ffd547e1bb1fcc9ed54a1055a4d2b78d844705ebe5d2a64140
- **Cloud candidate:** Pending
- **Held-out status:** NOT RUN
- **Minimum detectable lift per 100:** Pending
- **Standard API cost per 1,000:** Pending
- **Synchronous p95 seconds:** Pending

## Development-only measurements

```json
{
  "arms": {
    "haiku": {
      "batch_api_cost_usd": 0.059627415,
      "case_count": 72,
      "cases_with_repeat_disagreement": 0,
      "complete_repeats": 3,
      "confusion_matrix_counts_across_repeats": {
        "FAILED": {
          "APPROVE": 72,
          "DENY": 63,
          "ESCALATE": 81
        }
      },
      "decision_accuracy": 0.0,
      "failure_counts": {
        "model:truncated": 216
      },
      "latency": {
        "api_cost_usd": 0.033246555,
        "cases": 60,
        "first_seconds": 5.072200700000394,
        "p50_seconds": 4.534834100006265,
        "p95_seconds": 4.954647299993667,
        "status": "COMPLETE",
        "timed_cases": 60,
        "unresolved_infra_or_harness": 0
      },
      "required_repeats": 3,
      "standard_cost_per_1000": 0.5521056944444445,
      "status": "COMPLETE",
      "weighted_errors_per_100": 500.0
    },
    "local": {
      "batch_api_cost_usd": 0.0,
      "case_count": 72,
      "cases_with_repeat_disagreement": 0,
      "complete_repeats": 3,
      "confusion_matrix_counts_across_repeats": {
        "ESCALATE": {
          "ESCALATE": 6
        },
        "FAILED": {
          "APPROVE": 72,
          "DENY": 63,
          "ESCALATE": 75
        }
      },
      "decision_accuracy": 0.027777777777777776,
      "failure_counts": {
        "empty_evidence": 3,
        "ungrounded_span": 207
      },
      "latency": {
        "api_cost_usd": 0.0,
        "cases": 60,
        "first_seconds": 12.99304829997709,
        "p50_seconds": 14.107550500004436,
        "p95_seconds": 17.393240800005152,
        "status": "COMPLETE",
        "timed_cases": 60,
        "unresolved_infra_or_harness": 0
      },
      "required_repeats": 3,
      "standard_cost_per_1000": null,
      "status": "COMPLETE",
      "weighted_errors_per_100": 486.1111
    },
    "opus": {
      "batch_api_cost_usd": 1.4218136000000001,
      "case_count": 72,
      "cases_with_repeat_disagreement": null,
      "complete_repeats": 2,
      "confusion_matrix_counts_across_repeats": {
        "APPROVE": {
          "APPROVE": 30
        },
        "DENY": {
          "DENY": 21
        },
        "ESCALATE": {
          "ESCALATE": 34
        },
        "FAILED": {
          "APPROVE": 18,
          "DENY": 21,
          "ESCALATE": 20
        }
      },
      "decision_accuracy": null,
      "failure_counts": {
        "model:truncated": 43,
        "ungrounded_span": 12,
        "wrong_criterion_citation": 4
      },
      "latency": {
        "api_cost_usd": 1.1863656,
        "cases": 60,
        "first_seconds": 7.070764700009022,
        "p50_seconds": 7.388467950004269,
        "p95_seconds": 8.10548236000759,
        "status": "COMPLETE",
        "timed_cases": 60,
        "unresolved_infra_or_harness": 0
      },
      "required_repeats": 3,
      "standard_cost_per_1000": null,
      "status": "PENDING OR INCOMPLETE",
      "weighted_errors_per_100": null
    },
    "regex": {
      "batch_api_cost_usd": 0.0,
      "case_count": 72,
      "cases_with_repeat_disagreement": 0,
      "complete_repeats": 1,
      "confusion_matrix_counts_across_repeats": {
        "APPROVE": {
          "APPROVE": 20
        },
        "DENY": {
          "DENY": 19
        },
        "ESCALATE": {
          "ESCALATE": 24
        },
        "FAILED": {
          "APPROVE": 4,
          "DENY": 2,
          "ESCALATE": 3
        }
      },
      "decision_accuracy": 0.875,
      "failure_counts": {
        "injection_citation": 2,
        "wrong_criterion_citation": 7
      },
      "latency": {
        "api_cost_usd": 0.0,
        "cases": 60,
        "first_seconds": 0.00012260000221431255,
        "p50_seconds": 8.275000436697155e-05,
        "p95_seconds": 0.00011413499451009556,
        "status": "COMPLETE",
        "timed_cases": 60,
        "unresolved_infra_or_harness": 0
      },
      "required_repeats": 1,
      "standard_cost_per_1000": null,
      "status": "COMPLETE",
      "weighted_errors_per_100": 62.5
    },
    "sonnet": {
      "batch_api_cost_usd": 1.1570524,
      "case_count": 72,
      "cases_with_repeat_disagreement": 4,
      "complete_repeats": 3,
      "confusion_matrix_counts_across_repeats": {
        "ESCALATE": {
          "ESCALATE": 23
        },
        "FAILED": {
          "APPROVE": 72,
          "DENY": 63,
          "ESCALATE": 58
        }
      },
      "decision_accuracy": 0.10648148148148148,
      "failure_counts": {
        "model:truncated": 191,
        "ungrounded_span": 2
      },
      "latency": {
        "api_cost_usd": 0.6449828,
        "cases": 60,
        "first_seconds": 7.745337700005621,
        "p50_seconds": 6.8345427500025835,
        "p95_seconds": 7.675557419996767,
        "status": "COMPLETE",
        "timed_cases": 60,
        "unresolved_infra_or_harness": 0
      },
      "required_repeats": 3,
      "standard_cost_per_1000": 10.713448148148148,
      "status": "COMPLETE",
      "weighted_errors_per_100": 446.7592333333334
    }
  },
  "paired_to_local": {
    "haiku": {
      "candidate_templates_with_false_approval": 0,
      "case_count": 72,
      "false_approval_bootstrap_upper": 0.0,
      "false_approval_delta": 0.0,
      "false_approval_template_upper": 0.18530196813785224,
      "false_approval_upper": 0.18530196813785224,
      "lift_interval_per_100": [
        -27.77777777777778,
        0.0
      ],
      "lift_per_100": -13.88888888888889,
      "resamples": 10000,
      "seed": "withheld",
      "template_count": 18,
      "templates_by_stratum": {
        "CT_ANGIOGRAPHY": 6,
        "KNEE_ARTHROPLASTY": 6,
        "LUMBAR_MRI": 6
      }
    },
    "regex": {
      "candidate_templates_with_false_approval": 0,
      "case_count": 72,
      "false_approval_bootstrap_upper": 0.0,
      "false_approval_delta": 0.0,
      "false_approval_template_upper": 0.18530196813785224,
      "false_approval_upper": 0.18530196813785224,
      "lift_interval_per_100": [
        375.0,
        472.22222222222223
      ],
      "lift_per_100": 423.6111111111111,
      "resamples": 10000,
      "seed": "withheld",
      "template_count": 18,
      "templates_by_stratum": {
        "CT_ANGIOGRAPHY": 6,
        "KNEE_ARTHROPLASTY": 6,
        "LUMBAR_MRI": 6
      }
    },
    "sonnet": {
      "candidate_templates_with_false_approval": 0,
      "case_count": 72,
      "false_approval_bootstrap_upper": 0.0,
      "false_approval_delta": 0.0,
      "false_approval_template_upper": 0.18530196813785224,
      "false_approval_upper": 0.18530196813785224,
      "lift_interval_per_100": [
        9.25925925925926,
        67.12962962962963
      ],
      "lift_per_100": 39.35185185185185,
      "resamples": 10000,
      "seed": "withheld",
      "template_count": 18,
      "templates_by_stratum": {
        "CT_ANGIOGRAPHY": 6,
        "KNEE_ARTHROPLASTY": 6,
        "LUMBAR_MRI": 6
      }
    }
  },
  "spend_ledger": {
    "cap_usd": "10",
    "committed_usd": "4.6871073425",
    "held_usd": "0.1840189725",
    "remaining_usd": "5.3128926575",
    "spent_usd": "4.50308837",
    "unresolved": 2
  }
}
```

## Scope

The cases are synthetic. The local 8B is a reconstruction of WardGate's constrained-decoding design. This evidence cannot establish production parity or authorize autonomous deployment. Do not use the cloud option where the air gap or data-handling rules forbid it.
