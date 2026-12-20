# Polaris decision memo · Synthetic WardGate evaluation

> **G4 waived: labels not human-validated (human audit failed, kappa 0.3375)**

## LIFT BELOW MINIMUM

Do not adopt. The cloud option did better on this data, but by less than the minimum worth paying for.

- Weighted lift condition failed.
- False-approval upper bound 11.57% reached the 2% margin.

## Run record

- **Label gate (G4):** WAIVED, not passed (amendment d973f3b7961f1ec4eb0ccc4346ce7214c420ba08)
- **Stage A:** cc67a2d
- **Stage B:** f135588b618804bc9c99ada657740ccedebff788
- **Fixture:** 9d6906f6b65062fcb35acf90a6c26f0fc654b24eef64ee31af498932808ae725
- **Cloud candidate:** sonnet
- **Held-out status:** COMPLETE
- **Minimum detectable lift per 100:** 41.218534980708895
- **Standard API cost per 1,000:** 10.681218888888889
- **Synchronous p95 seconds:** 7.675557419996767

## Measurements

```json
{
  "arms": {
    "haiku": {
      "api_cost_usd": [
        null,
        null,
        null
      ],
      "decision_accuracy": [
        0.0,
        0.0,
        0.0
      ],
      "failed_output_rate": [
        1.0,
        1.0,
        1.0
      ],
      "false_approval_count": [
        0,
        0,
        0
      ],
      "status": [
        "COMPLETE",
        "COMPLETE",
        "COMPLETE"
      ],
      "unresolved_infra_rate": [
        0.0,
        0.0,
        0.0
      ],
      "weighted_error_per_100": [
        500.0,
        500.0,
        500.0
      ]
    },
    "local": {
      "api_cost_usd": [
        null,
        null,
        null
      ],
      "decision_accuracy": [
        0.025,
        0.025,
        0.025
      ],
      "failed_output_rate": [
        0.975,
        0.975,
        0.975
      ],
      "false_approval_count": [
        0,
        0,
        0
      ],
      "status": [
        "COMPLETE",
        "COMPLETE",
        "COMPLETE"
      ],
      "unresolved_infra_rate": [
        0.0,
        0.0,
        0.0
      ],
      "weighted_error_per_100": [
        487.5,
        487.5,
        487.5
      ]
    },
    "regex": {
      "api_cost_usd": [
        null
      ],
      "decision_accuracy": [
        0.8833
      ],
      "failed_output_rate": [
        0.0917
      ],
      "false_approval_count": [
        0
      ],
      "status": [
        "COMPLETE"
      ],
      "unresolved_infra_rate": [
        0.0
      ],
      "weighted_error_per_100": [
        55.0
      ]
    },
    "sonnet": {
      "api_cost_usd": [
        null,
        null,
        null
      ],
      "decision_accuracy": [
        0.1083,
        0.1333,
        0.125
      ],
      "failed_output_rate": [
        0.8917,
        0.8667,
        0.875
      ],
      "false_approval_count": [
        0,
        0,
        0
      ],
      "status": [
        "COMPLETE",
        "COMPLETE",
        "COMPLETE"
      ],
      "unresolved_infra_rate": [
        0.0,
        0.0,
        0.0
      ],
      "weighted_error_per_100": [
        445.8333,
        433.3333,
        437.5
      ]
    }
  },
  "decision_flips_under_weights": [],
  "not_scored": {},
  "secondary_family": {
    "alpha_per_comparison": 0.01,
    "comparisons": {
      "haiku vs local": {
        "candidate_templates_with_false_approval": 0,
        "case_count": 120,
        "false_approval_bootstrap_upper": 0.0,
        "false_approval_delta": 0.0,
        "false_approval_template_upper": 0.11570330822202782,
        "false_approval_upper": 0.11570330822202782,
        "lift_interval_per_100": [
          0.0,
          29.187499999996668
        ],
        "lift_per_100": 12.5,
        "resamples": 10000,
        "seed": ***SEED-WITHHELD***,
        "template_count": 30,
        "templates_by_stratum": {
          "CT_ANGIOGRAPHY": 10,
          "KNEE_ARTHROPLASTY": 10,
          "LUMBAR_MRI": 10
        }
      },
      "haiku vs regex": {
        "candidate_templates_with_false_approval": 0,
        "case_count": 120,
        "false_approval_bootstrap_upper": 0.0,
        "false_approval_delta": 0.0,
        "false_approval_template_upper": 0.11570330822202782,
        "false_approval_upper": 0.11570330822202782,
        "lift_interval_per_100": [
          391.66666666666663,
          490.8333333333333
        ],
        "lift_per_100": 445.0,
        "resamples": 10000,
        "seed": ***SEED-WITHHELD***,
        "template_count": 30,
        "templates_by_stratum": {
          "CT_ANGIOGRAPHY": 10,
          "KNEE_ARTHROPLASTY": 10,
          "LUMBAR_MRI": 10
        }
      },
      "local vs regex": {
        "candidate_templates_with_false_approval": 0,
        "case_count": 120,
        "false_approval_bootstrap_upper": 0.0,
        "false_approval_delta": 0.0,
        "false_approval_template_upper": 0.11570330822202782,
        "false_approval_upper": 0.11570330822202782,
        "lift_interval_per_100": [
          378.3333333333333,
          481.66666666666663
        ],
        "lift_per_100": 432.5,
        "resamples": 10000,
        "seed": ***SEED-WITHHELD***,
        "template_count": 30,
        "templates_by_stratum": {
          "CT_ANGIOGRAPHY": 10,
          "KNEE_ARTHROPLASTY": 10,
          "LUMBAR_MRI": 10
        }
      },
      "sonnet vs haiku": {
        "candidate_templates_with_false_approval": 0,
        "case_count": 120,
        "false_approval_bootstrap_upper": 0.0,
        "false_approval_delta": 0.0,
        "false_approval_template_upper": 0.11570330822202782,
        "false_approval_upper": 0.11570330822202782,
        "lift_interval_per_100": [
          -86.1111111111111,
          -36.11111111111111
        ],
        "lift_per_100": -61.11111111111111,
        "resamples": 10000,
        "seed": ***SEED-WITHHELD***,
        "template_count": 30,
        "templates_by_stratum": {
          "CT_ANGIOGRAPHY": 10,
          "KNEE_ARTHROPLASTY": 10,
          "LUMBAR_MRI": 10
        }
      },
      "sonnet vs regex": {
        "candidate_templates_with_false_approval": 0,
        "case_count": 120,
        "false_approval_bootstrap_upper": 0.0,
        "false_approval_delta": 0.0,
        "false_approval_template_upper": 0.11570330822202782,
        "false_approval_upper": 0.11570330822202782,
        "lift_interval_per_100": [
          320.55555555555554,
          441.6666666666667
        ],
        "lift_per_100": 383.8888888888889,
        "resamples": 10000,
        "seed": ***SEED-WITHHELD***,
        "template_count": 30,
        "templates_by_stratum": {
          "CT_ANGIOGRAPHY": 10,
          "KNEE_ARTHROPLASTY": 10,
          "LUMBAR_MRI": 10
        }
      }
    },
    "k": 5
  },
  "template_shares": {
    "T-CTA-HO08": 0.02857142857142857,
    "T-CTA-HO12": 0.08571428571428573,
    "T-CTA-HO04": -0.028571428571428584,
    "T-CTA-HO09": -7.612957883143932e-18,
    "T-CTA-HO05": 0.05714285714285715,
    "T-CTA-HO10": 0.08571428571428573,
    "T-CTA-HO01": -7.612957883143932e-18,
    "T-CTA-HO07": -7.612957883143932e-18,
    "T-CTA-HO03": -7.612957883143932e-18,
    "T-CTA-HO06": 0.08571428571428573,
    "T-KA-HO11": -7.612957883143932e-18,
    "T-KA-HO03": -7.612957883143932e-18,
    "T-KA-HO06": -7.612957883143932e-18,
    "T-KA-HO09": 0.05714285714285715,
    "T-KA-HO07": -7.612957883143932e-18,
    "T-KA-HO05": 0.08571428571428573,
    "T-KA-HO04": -7.612957883143932e-18,
    "T-KA-HO02": 0.05714285714285715,
    "T-KA-HO10": 0.08571428571428573,
    "T-KA-HO01": 0.05714285714285715,
    "T-LM-HO12": -7.612957883143932e-18,
    "T-LM-HO09": 0.08571428571428573,
    "T-LM-HO03": 0.02857142857142857,
    "T-LM-HO07": -7.612957883143932e-18,
    "T-LM-HO05": 0.08571428571428573,
    "T-LM-HO01": 0.05714285714285715,
    "T-LM-HO04": -7.612957883143932e-18,
    "T-LM-HO11": -7.612957883143932e-18,
    "T-LM-HO10": 0.08571428571428573,
    "T-LM-HO02": -7.612957883143932e-18
  },
  "templates_over_25_percent": [],
  "weight_sensitivity": {
    "20_5_1": {
      "comparison": {
        "candidate_templates_with_false_approval": 0,
        "case_count": 120,
        "false_approval_bootstrap_upper": 0.0,
        "false_approval_delta": 0.0,
        "false_approval_template_upper": 0.11570330822202782,
        "false_approval_upper": 0.11570330822202782,
        "lift_interval_per_100": [
          29.166666666666668,
          68.05555555555556
        ],
        "lift_per_100": 48.61111111111111,
        "resamples": 10000,
        "seed": ***SEED-WITHHELD***,
        "template_count": 30,
        "templates_by_stratum": {
          "CT_ANGIOGRAPHY": 10,
          "KNEE_ARTHROPLASTY": 10,
          "LUMBAR_MRI": 10
        }
      },
      "minimum_lift_per_100": 121.52777777777777,
      "outcome": "LIFT BELOW MINIMUM"
    },
    "5_5_1": {
      "comparison": {
        "candidate_templates_with_false_approval": 0,
        "case_count": 120,
        "false_approval_bootstrap_upper": 0.0,
        "false_approval_delta": 0.0,
        "false_approval_template_upper": 0.11570330822202782,
        "false_approval_upper": 0.11570330822202782,
        "lift_interval_per_100": [
          29.166666666666668,
          68.05555555555556
        ],
        "lift_per_100": 48.61111111111111,
        "resamples": 10000,
        "seed": ***SEED-WITHHELD***,
        "template_count": 30,
        "templates_by_stratum": {
          "CT_ANGIOGRAPHY": 10,
          "KNEE_ARTHROPLASTY": 10,
          "LUMBAR_MRI": 10
        }
      },
      "minimum_lift_per_100": 121.52777777777777,
      "outcome": "LIFT BELOW MINIMUM"
    }
  }
}
```

## Scope

The cases are synthetic. The local 8B is a reconstruction of WardGate ADR 0003. This evidence cannot establish production parity or authorize autonomous deployment. Do not use the cloud option where the air gap or data-handling rules forbid it.
