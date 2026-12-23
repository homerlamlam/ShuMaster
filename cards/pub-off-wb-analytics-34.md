---
agent:
  timeout_sec: 600
---

If average session duration was more than 2 at any time since October 29, make a line plot of it since then
Offline WorkBench simulation only. Today is 2023-11-29. Never send messages or modify real accounts. Submit a JSON array of simulated actions. Preserve string IDs. Use action create_plot with time_min and time_max (inclusive YYYY-MM-DD), value_to_plot (total_visits, user_engaged, session_duration_seconds or visits_<source>), plot_type (bar, line, histogram). The simulated tool aggregates daily and plots the requested series.
Final delivery: actions.json. Keep original inputs unless asked to move them. Do not leave other files.

<!-- Upstream: OFF WB:analytics/34 | https://github.com/olly-styles/WorkBench/blob/49c7dfd00c03d384ec59ea57374f50b766aa5613/data/processed/tasks_and_outcomes/analytics_tasks_and_outcomes.csv -->
