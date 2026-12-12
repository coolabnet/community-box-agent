# Decision records

v0.3 (2026-12-12) adds ADRs 0011–0018 after the [design review debate](../reviews/2026-12-12-design-debate.md). Superseded records are kept for history, with the withdrawn claims removed.

| # | Decision | Status |
| --- | --- | --- |
| 0001 | [Deterministic core; models phrase and suggest, the core decides](0001-deterministic-core.md) | Accepted, amended by 0011 |
| 0002 | [Hermes is the messaging gateway; its agent loop is optional and restricted](0002-hermes-role.md) | Superseded by 0018 |
| 0003 | [No answer without a source the box can show](0003-grounding.md) | Superseded by 0016 |
| 0004 | [Only playbooks change the box or routers](0004-playbooks-and-risk-classes.md) | Accepted, amended by 0012 and 0013 |
| 0005 | [One signed knowledge pack and one embedding model for every tier](0005-one-knowledge-pack.md) | Accepted, amended in v0.3 |
| 0006 | [Pi 5 4GB is the floor; the pilot buys 8GB](0006-hardware-tiers.md) | Superseded by 0017 |
| 0007 | [Plain Docker Compose as the service layer, installed as bundles](0007-docker-compose-services.md) | Accepted, amended in v0.3 |
| 0008 | [Flashable images plus a USB kit](0008-distribution.md) | Accepted, amended in v0.3 |
| 0009 | [Admin identity: pairing at the box plus a Telegram allowlist](0009-admin-identity.md) | Superseded by 0011 |
| 0010 | [Only openly licensed models, voices and sources in the public image](0010-licences.md) | Proposed (open decision 6) |
| 0011 | [Models propose, policy authorizes, the executor checks again](0011-authority-chain.md) | Accepted (pairing details: open decision 1) |
| 0012 | [Durable workflows and power-loss recovery](0012-durable-workflows-and-power-loss.md) | Accepted |
| 0013 | [Risk classes follow how a change can be undone, with R2-H for flashing](0013-risk-classes-by-recovery.md) | Accepted |
| 0014 | [A management path that does not depend on the mesh](0014-physical-topology.md) | Accepted |
| 0015 | [Offline client and one voice transport, decided on real phones](0015-offline-client-and-voice.md) | Proposed (decided at gate G1) |
| 0016 | [Steps, numbers and compatibility come from reviewed sources; the writer only explains](0016-grounding-cards-facts-first.md) | Accepted |
| 0017 | [Pi 5 8GB is the field profile; 4GB is a lab floor test](0017-field-profile.md) | Accepted (open decision 9 resolved) |
| 0018 | [A versioned turn API; Hermes is an M0 experiment with a hard go/no-go](0018-turn-api-and-hermes-experiment.md) | Accepted (go/no-go at gate G1) |
