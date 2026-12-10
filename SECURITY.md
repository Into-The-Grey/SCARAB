# Security policy

SCARAB is a local-first desktop application in early development. Do not store credentials,
private keys, or sensitive research records in the repository. Application data is stored in
the operating-system per-user application data directory.

Imported `.ino` files are treated as untrusted, unreviewed data and are never executed.
Restricted research uses a separate schema and documentation editor, has no source-code
field, and cannot be restored as a script or exported as executable source. Risk
classifications describe handling restrictions; they do not prove a record is safe or
authorized. No compilation, hardware control, payload execution, payload generation, or
firmware deployment is implemented. See
[research record boundaries](docs/security/RESEARCH_RECORD_BOUNDARIES.md).

Report security concerns privately to the repository maintainer. Do not include live
credentials or operational exploit material in public issues. Only test systems for which
you have explicit authorization.
