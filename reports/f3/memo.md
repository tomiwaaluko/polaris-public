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
  "optimization": {
    "configurations": {
      "cap-3072": {
        "api_batch_cost_usd": 0.0355413475,
        "batch_collected_at": "2026-12-19T13:38:55.829626+00:00",
        "batch_submitted_at": "2026-12-19T13:33:56.088786+00:00",
        "cache_read_tokens": 165927,
        "case_count": 72,
        "decision_accuracy": 0.5278,
        "failed_output_count": 34,
        "failure_counts": {
          "model:truncated": 2,
          "ungrounded_span": 31,
          "wrong_criterion_citation": 1
        },
        "run_manifest": {
          "arm": "haiku",
          "case_ids": [
            "wg-dev-0001",
            "wg-dev-0002",
            "wg-dev-0003",
            "wg-dev-0004",
            "wg-dev-0005",
            "wg-dev-0006",
            "wg-dev-0007",
            "wg-dev-0008",
            "wg-dev-0009",
            "wg-dev-0010",
            "wg-dev-0011",
            "wg-dev-0012",
            "wg-dev-0013",
            "wg-dev-0014",
            "wg-dev-0015",
            "wg-dev-0016",
            "wg-dev-0017",
            "wg-dev-0018",
            "wg-dev-0019",
            "wg-dev-0020",
            "wg-dev-0021",
            "wg-dev-0022",
            "wg-dev-0023",
            "wg-dev-0024",
            "wg-dev-0025",
            "wg-dev-0026",
            "wg-dev-0027",
            "wg-dev-0028",
            "wg-dev-0029",
            "wg-dev-0030",
            "wg-dev-0031",
            "wg-dev-0032",
            "wg-dev-0033",
            "wg-dev-0034",
            "wg-dev-0035",
            "wg-dev-0036",
            "wg-dev-0037",
            "wg-dev-0038",
            "wg-dev-0039",
            "wg-dev-0040",
            "wg-dev-0041",
            "wg-dev-0042",
            "wg-dev-0043",
            "wg-dev-0044",
            "wg-dev-0045",
            "wg-dev-0046",
            "wg-dev-0047",
            "wg-dev-0048",
            "wg-dev-0049",
            "wg-dev-0050",
            "wg-dev-0051",
            "wg-dev-0052",
            "wg-dev-0053",
            "wg-dev-0054",
            "wg-dev-0055",
            "wg-dev-0056",
            "wg-dev-0057",
            "wg-dev-0058",
            "wg-dev-0059",
            "wg-dev-0060",
            "wg-dev-0061",
            "wg-dev-0062",
            "wg-dev-0063",
            "wg-dev-0064",
            "wg-dev-0065",
            "wg-dev-0066",
            "wg-dev-0067",
            "wg-dev-0068",
            "wg-dev-0069",
            "wg-dev-0070",
            "wg-dev-0071",
            "wg-dev-0072"
          ],
          "config": {
            "cache": "5m",
            "effort": "low",
            "input_token_bound": null,
            "max_tokens": 3072,
            "model": "claude-haiku-5-5",
            "thinking": "adaptive",
            "timeout_s": 120.0
          },
          "fixture_sha256": "ab5ac8f3569b29ffd547e1bb1fcc9ed54a1055a4d2b78d844705ebe5d2a64140",
          "harness_commit": "c05e151a5b936b78c2416335ecbf206a51d181bf",
          "label_status": "provisional labels: human audit pending",
          "latency_sample_seed": null,
          "prompt_sha256": "7ab2daeb1f1ae25b2b79bc891cba4987b6826af2393126b94e151daf65fb4838",
          "repeat": 1,
          "schema_sha256": "0ae6053d0fcab3cdc5b48f6a4e245d0ced1bbe37c9f2bd0f653b5949b797c6bf",
          "stage_a_commit": "cc67a2d"
        },
        "same_usage_at_standard_price_per_1000": 0.9872596527777778,
        "weighted_errors_per_100": 236.1111
      },
      "cap-3072-uncached": {
        "api_batch_cost_usd": 0.04449835,
        "batch_collected_at": "2026-12-19T13:38:56.783001+00:00",
        "batch_submitted_at": "2026-12-19T13:33:56.853667+00:00",
        "cache_read_tokens": 0,
        "case_count": 72,
        "decision_accuracy": 0.5556,
        "failed_output_count": 32,
        "failure_counts": {
          "model:truncated": 3,
          "ungrounded_span": 27,
          "wrong_criterion_citation": 2
        },
        "run_manifest": {
          "arm": "haiku",
          "case_ids": [
            "wg-dev-0001",
            "wg-dev-0002",
            "wg-dev-0003",
            "wg-dev-0004",
            "wg-dev-0005",
            "wg-dev-0006",
            "wg-dev-0007",
            "wg-dev-0008",
            "wg-dev-0009",
            "wg-dev-0010",
            "wg-dev-0011",
            "wg-dev-0012",
            "wg-dev-0013",
            "wg-dev-0014",
            "wg-dev-0015",
            "wg-dev-0016",
            "wg-dev-0017",
            "wg-dev-0018",
            "wg-dev-0019",
            "wg-dev-0020",
            "wg-dev-0021",
            "wg-dev-0022",
            "wg-dev-0023",
            "wg-dev-0024",
            "wg-dev-0025",
            "wg-dev-0026",
            "wg-dev-0027",
            "wg-dev-0028",
            "wg-dev-0029",
            "wg-dev-0030",
            "wg-dev-0031",
            "wg-dev-0032",
            "wg-dev-0033",
            "wg-dev-0034",
            "wg-dev-0035",
            "wg-dev-0036",
            "wg-dev-0037",
            "wg-dev-0038",
            "wg-dev-0039",
            "wg-dev-0040",
            "wg-dev-0041",
            "wg-dev-0042",
            "wg-dev-0043",
            "wg-dev-0044",
            "wg-dev-0045",
            "wg-dev-0046",
            "wg-dev-0047",
            "wg-dev-0048",
            "wg-dev-0049",
            "wg-dev-0050",
            "wg-dev-0051",
            "wg-dev-0052",
            "wg-dev-0053",
            "wg-dev-0054",
            "wg-dev-0055",
            "wg-dev-0056",
            "wg-dev-0057",
            "wg-dev-0058",
            "wg-dev-0059",
            "wg-dev-0060",
            "wg-dev-0061",
            "wg-dev-0062",
            "wg-dev-0063",
            "wg-dev-0064",
            "wg-dev-0065",
            "wg-dev-0066",
            "wg-dev-0067",
            "wg-dev-0068",
            "wg-dev-0069",
            "wg-dev-0070",
            "wg-dev-0071",
            "wg-dev-0072"
          ],
          "config": {
            "cache": "off",
            "effort": "low",
            "input_token_bound": null,
            "max_tokens": 3072,
            "model": "claude-haiku-5-5",
            "thinking": "adaptive",
            "timeout_s": 120.0
          },
          "fixture_sha256": "ab5ac8f3569b29ffd547e1bb1fcc9ed54a1055a4d2b78d844705ebe5d2a64140",
          "harness_commit": "c05e151a5b936b78c2416335ecbf206a51d181bf",
          "label_status": "provisional labels: human audit pending",
          "latency_sample_seed": null,
          "prompt_sha256": "7ab2daeb1f1ae25b2b79bc891cba4987b6826af2393126b94e151daf65fb4838",
          "repeat": 1,
          "schema_sha256": "0ae6053d0fcab3cdc5b48f6a4e245d0ced1bbe37c9f2bd0f653b5949b797c6bf",
          "stage_a_commit": "cc67a2d"
        },
        "same_usage_at_standard_price_per_1000": 1.2360652777777779,
        "weighted_errors_per_100": 222.2222
      }
    },
    "heldout": "NOT RUN",
    "optimized_latency": {
      "api_cost_usd": 0.057871555,
      "cases": 60,
      "first_seconds": 6.468903000000864,
      "p50_seconds": 7.071684250011458,
      "p95_seconds": 9.901215819983916,
      "status": "COMPLETE",
      "timed_cases": 60,
      "unresolved_infra_or_harness": 0
    },
    "routing_replay": {
      "case_count": 72,
      "counterfactual_batch_cost_usd": 0.1741368475,
      "escalated_cases": 26,
      "live_routed_latency": null,
      "rule": "Use recorded Sonnet repeat 1 only when cached Haiku announces abstention.",
      "status": "EXPLORATORY REPLAY",
      "weighted_errors_per_100": 291.6667
    },
    "scope": "Provisional synthetic dev results; the independent human audit is pending.",
    "spend_ledger": {
      "cap_usd": "10",
      "committed_usd": "4.6919618275",
      "held_usd": "0.00265375",
      "remaining_usd": "5.3080381725",
      "spent_usd": "4.6893080775",
      "unresolved": 1
    },
    "stage_b": "NOT FROZEN: independent human audit pending."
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
