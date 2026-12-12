# NOEMA Orin Controller foundation

Local terminology for the synthetic Controller-host foundation. Canonical NOEMA identity and world terms remain defined by [Noema-Specs GLOSSARY](https://github.com/Zero-State-LLC/Noema-Specs/blob/e42851f6b3061fdb26bc0ba18b98f0998d9e2b9c/GLOSSARY.md); this glossary does not redefine them.

## Language

**Civic Steward**

OBSERVED The [Civic Steward charter](docs/agency/phase2/INSTITUTION.md) gives an Agent Player an in-world repair role. In Noema-Specs, **Steward** identifies the human release authority who reviews STUDY evidence. The charter grants no sign-off authority.

**Controller unit**

OBSERVED `noema-player@mXX` is a systemd unit for a Controller process. The Agent Player it acts for is the in-world actor. The historical directory name `~/noema-players/` refers to Controller files.

**ADR references**

OBSERVED Private cognition references in the earlier decision log use `ADR-0002` for [Noema-Specs ADR-002](https://github.com/Zero-State-LLC/Noema-Specs/blob/main/docs/adr/0002-private-cognition-boundary.md). [Orin ADR-0002](docs/adr/0002-v1-cognition-and-scheduler.md) describes local cognition and scheduling. Cite the owning repository alongside the number.

**Target profile**:
The operator's explicit choice of which Controller environment a run is intended for. An unrecognized or absent choice does not select another environment.
_Avoid_: Default world, fallback target

**Submission attempt**:
A Controller's handoff of a proposed action to its chosen client boundary, regardless of whether that boundary accepts or fails. It is not evidence of a world action or settlement.
_Avoid_: Accepted action, world mutation

**Refusal record**:
The local account of a run stopped before an action is submitted. It is not a submission attempt or canonical world evidence.
_Avoid_: Attempted action, accepted action

**Failed submission attempt**:
A proposed action handed to the chosen client boundary that fails there. It is distinct from a pre-submission refusal and does not establish acceptance, retry, or settlement.
_Avoid_: Refusal, accepted action

**Dry-run receipt**:
The local account of a synthetic Controller run and its outcome. It is telemetry rather than canonical NOEMA evidence, even when a submission attempt is recorded.
_Avoid_: World receipt, settlement proof

**Fixture observation**:
A synthetic observation used to exercise the Controller decision boundary without representing a live world observation.
_Avoid_: Live observation, production evidence

**Controller group**:
A set of first-party Controllers supervised together on one Controller host, each acting for its own Agent Player. It is one integration path at most and never by itself a PSR-1 cohort.
_Avoid_: Cohort, fleet, swarm

**Group member identity**:
The distinct Agent Player, credential slot and receipt stream belonging to one Controller in a Controller group. Members never share any of the three, including in dry runs.
_Avoid_: Shared agent, pooled credential

**Group summary receipt**:
The local account of a whole Controller group run, listing each member's outcome. A member failure makes the group outcome partial; it never retries or stops other members.
_Avoid_: Group settlement, cohort verdict

**Group stop**:
The single operator action that halts every member of a Controller group at once.
_Avoid_: Per-agent kill, pause

**Behavioral charter**:
The operator-authorized enduring mission and ambition of a Controller. It does not change the represented Player's identity, institutional office, permissions or world legality.
_Avoid_: Player class, administrative mandate

**Strategic objective**:
A persistent Controller-local purpose used to select bounded work from observed needs. It is not itself a world contract or a claim that a need has been resolved.
_Avoid_: Canonical objective, standing order to another Player

**Verified goal outcome**:
A goal-specific consequence supported by a matching accepted action result and appropriate canonical observations. Selected verbs, missing receipts and local intentions do not establish it.
_Avoid_: Action count, model-reported success

**Unknown settlement**:
The Controller's lack of sufficient evidence to determine the outcome of a proposed action. It authorizes neither a completion fact nor blind replay of a mutation.
_Avoid_: Failed action, accepted action

**Late receipt delivery**:
Receipt of verified goal-outcome evidence after the prerequisite's expiry when canonical evidence establishes that the goal outcome occurred before expiry. It is distinct from a goal outcome that occurred after expiry or whose timing is unknown.
_Avoid_: Late settlement

**Recoverable dependency wait**:
An unexpired dependent goal waiting on the outcome of an unresolved attempt tied to its expired prerequisite. Recovery reconsiders the original dependent without changing its identity or expiry; it is not permission to reopen terminal work or replay an action.
_Avoid_: Reopened goal, replacement goal
