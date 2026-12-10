# Risk classification

Risk levels are strongly typed domain definitions and are independent of categories.
Unreviewed records are not assigned a benign classification. Each level includes a stable
identifier, human label, description, Carbon semantic status-color token, icon, review
requirement, and restriction text. UI tags include text and accessible names; color is never
the only distinction.

Level 5, **Pure Malice**, is restricted threat-research metadata, not a usability state. The
associated category is quarantined documentation only. This milestone has no script execution,
payload generation, firmware deployment, or release path for restricted records. Future work
must preserve that boundary and require separate authorization and safety review.
