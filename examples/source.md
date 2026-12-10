# SYNTHETIC EXAMPLE — NOT A REAL STUDY

This synthetic example material is provided only to exercise the presentation organizer and must not be cited as a real study.

The research problem is whether a lightweight scheduling method can reduce waiting time in a shared computational laboratory without changing user priorities.

Previous approaches relied on static queues, which made short jobs wait behind long jobs and created a measurable resource-allocation challenge.

The proposed method uses two queues and a deterministic aging rule, while preserving the original priority assigned by the laboratory administrator.

The experimental protocol compares the proposed scheduler with a static queue using the same synthetic workload and identical resource limits.

The method assigns each waiting job an aging score that increases every 30 seconds, and no job is allowed to bypass the administrator-defined priority class.

In this synthetic example, the proposed method reduced median waiting time from 120 seconds to 84 seconds across the supplied test workload.

The synthetic result corresponds to a 30% reduction in median waiting time, but this number describes only the supplied example data.

A control run with the aging rule disabled produced a median waiting time of 119 seconds under the same synthetic workload.

The method improved short-job waiting time while the administrator-defined ordering of priority classes remained unchanged in this example.

A limitation is that the example contains only one workload and does not establish performance on real laboratory logs.

The result may not generalize to heterogeneous hardware because the synthetic experiment assumes equivalent worker nodes.

The reproducibility check records the scheduler configuration, workload seed, and queue definitions alongside the example output.

The conclusion is bounded: the example illustrates a testable scheduling mechanism and does not demonstrate effectiveness in production.

Future work should repeat the comparison on real logs and report variability across workloads before making a broader claim.
