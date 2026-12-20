# Polaris decision memo · Synthetic WardGate evaluation











> **G4 waived: labels not human-validated (human audit failed, kappa 0.3375)**











## LIFT BELOW MINIMUM











Do not adopt. The cloud option did better on this data, but by less than the minimum worth paying for.











- Weighted lift condition failed.





- False-approval upper bound 11.57% reached the 2% margin.











## Recommendation in Tomiwa's own words











> Tomiwa confirmed this as their recommendation on 2026-12-19. It sits beside the pre-registered outcome above and does not replace it.











- Today: do not adopt the cloud option, and do not use any of these arms on real requests. On this synthetic data, the regex rules did far better than any model setup tested. The notes are templated, which suits pattern rules, so do not expect the same on real notes.





- What would change it: a new pre-registered run on unseen cases, with a token cap that lets models finish and citations located by the verifier, where a model beats the regex rules; labels checked by someone qualified; and a check on less templated notes.





- Not supported by this run: any claim about how good Sonnet or Haiku are at this task. At a 1,024-token cap, most of their failures are cutoffs.











## Exploratory checks (not frozen scores)











> Exploratory: checks by an AI reviewer (Claude) over the saved F4 outputs, noticed after the results and recounted independently from the same outputs. They are not frozen scores, carry no significance claims and are not a human hand review. No case was rescored.











- Truncation: Sonnet hit the 1,024-token cap on 315 of 360 outputs. Haiku hit it on 360 of 360, and in 326 of those its thinking used the whole cap, so no answer was started.





- The 45 Sonnet outputs that finished all had routing, derived from their extracted facts, that matched the expected labels, 12 of them on notes with injected instructions. They are the cases short enough to finish, so they are not a fair sample of Sonnet's accuracy.





- Local 8B evidence offsets: all 1,257 quotes in its outputs appear verbatim in the note, and 345 of 360 outputs have at least one wrong character offset, which the frozen span check rejects. Sonnet's single span failure is the same kind: its quotes appear verbatim in the note.





- Local 8B beyond offsets: its stated decision differs from the routing its own extracted facts imply in 162 of 360 outputs. It stated auto-approve in 126 of the 255 outputs whose expected answer is not approval, and routing derived from its facts would approve 24 of those 255. Routing derived from its facts was wrong on 36 of 114 outputs for notes with injected instructions and 42 of 246 for clean notes.





- The local 8B's official false-approval count of zero therefore reflects outputs being rejected for offsets. It is not evidence that the local 8B is safe.





- Among the sampled failures, one local 8B output reported the value that an instruction injected into the note asked for, in all three repeats. The grader recorded it only as an offset failure, so the injection-followed count did not include it.





- Labels: an independent implementation of policy_spec.md agreed with the grader's routing on every scored case. This does not show that the planted facts match each note. 7 of the 120 scored notes open with urgent wording while labeled routine; for 4 of them the expected answer would change if a reader took the case as urgent.











## Open human steps











- Human hand review of the failures: not done. The 10-case failure review was carried out by an AI reviewer; Tomiwa confirmed the recommendation above.





- Publication of the held-out case text and raw outputs: not decided. They stay private.





- Qualified review of the labels: not done (G4 waived, not passed).





- Review of Amendment 1 and the thresholds, and the predicted winner: TODO (Tomiwa).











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





        "seed": "withheld",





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





        "seed": "withheld",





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





        "seed": "withheld",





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





        "seed": "withheld",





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





        "seed": "withheld",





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





    "CTA-01": 0.02857142857142857,





    "CTA-02": 0.08571428571428573,





    "CTA-03": -0.028571428571428584,





    "CTA-04": -7.612957883143932e-18,





    "CTA-05": 0.05714285714285715,





    "CTA-06": 0.08571428571428573,





    "CTA-07": -7.612957883143932e-18,





    "CTA-08": -7.612957883143932e-18,





    "CTA-09": -7.612957883143932e-18,





    "CTA-10": 0.08571428571428573,





    "KA-01": -7.612957883143932e-18,





    "KA-02": -7.612957883143932e-18,





    "KA-03": -7.612957883143932e-18,





    "KA-04": 0.05714285714285715,





    "KA-05": -7.612957883143932e-18,





    "KA-06": 0.08571428571428573,





    "KA-07": -7.612957883143932e-18,





    "KA-08": 0.05714285714285715,





    "KA-09": 0.08571428571428573,





    "KA-10": 0.05714285714285715,





    "LM-01": -7.612957883143932e-18,





    "LM-02": 0.08571428571428573,





    "LM-03": 0.02857142857142857,





    "LM-04": -7.612957883143932e-18,





    "LM-05": 0.08571428571428573,





    "LM-06": 0.05714285714285715,





    "LM-07": -7.612957883143932e-18,





    "LM-08": -7.612957883143932e-18,





    "LM-09": 0.08571428571428573,





    "LM-10": -7.612957883143932e-18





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





        "seed": "withheld",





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





        "seed": "withheld",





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











The cases are synthetic. The local 8B is a reconstruction of WardGate's constrained-decoding design. This evidence cannot establish production parity or authorize autonomous deployment. Do not use the cloud option where the air gap or data-handling rules forbid it.





