"""Loading the reference fleet (``reference/``) as kernel input; see ``reference/README.md``.

Public: the application's expert view serves the fleet through this module (ADR 0030), and the
kernel tests load it as real input. One source for the documents, the masses and the flap
deflections.
"""

import json
from enum import Enum
from pathlib import Path
from typing import Any, Self

from aero_kernel.geometry_properties import MainWingProperties
from aero_kernel.schema import AircraftInput
from pydantic import BaseModel, ConfigDict, model_validator

REFERENCE_DIR = Path(__file__).resolve().parent / "reference"

# ``Any`` is the raw-JSON boundary: the document is validated by ``AirplaneGeometry`` afterwards.


class FleetMember(Enum):
    """An aircraft of the reference fleet.

    Attributes:
        json_path: The copy of the geometry document.
        mass_kg: The mass the tests pass as ``aircraft-mass`` (README for its source).
        asb_reference: AeroSandbox 4.2.9's ``(area(type="planform", include_centerline_distance=True),
            span(type="yz", include_centerline_distance=True), mean_aerodynamic_chord())`` of the main wing in m^2, m, m, frozen so the fast tier needs
            no AeroSandbox; ``test_geometry_properties`` checks them against the real one.
    """

    BRYAN = (
        "bryan/bryan.airplane.json",
        0.151,
        (0.0700246334494812, 0.5470385422650689, 0.13280160307833674),
    )
    JAGUAR = (
        "jaguar/flugzeug.json",
        0.160,
        (0.06465165601284742, 0.624210916480389, 0.10498485405652615),
    )
    CHEKKER = (
        "chekker/flugzeug.json",
        0.439,
        (0.13593819641333416, 0.8641237898707764, 0.16147835300713256),
    )
    BELEMNITOS = (
        "belemnitos/flugzeug.json",
        0.280,  # estimated total mass, maintainer 2026-10-26; exact value after the build
        (0.1997453990895134, 1.4992332323342878, 0.1398699109383301),
    )
    WIESEL = (
        "wiesel/wiesel.airplane.json",
        0.625,
        (0.14046014819687722, 0.9146176960978459, 0.16265318641915597),
    )
    RV7 = (
        "rv7/rv7.airplane.json",
        0.500,  # approx., maintainer 2026-10-25
        (0.15006000000000005, 0.8200000000000003, 0.183),
    )
    # The 28 plan models of the plugin batch 2026-11-05 (DB ids 99-126, #1372). Since gh-1448 their
    # documents are the digitising team's current exports (bauplan-digitalisierung 2.8.1, commit dc83662
    # of szymansk/da3Dalus-plugins), copied as delivered; each mass and its source are in the README
    # (maintainer, 2026-11-07).
    A6M2_ZERO = (
        "a6m2_zero/a6m2_zero.airplane.json",
        0.36,  # DB value; the six 0.75 m warbirds share dimensions (maintainer)
        (0.09479807326962095, 0.7474914295219584, 0.13407792070363186),
    )
    AERONCA_CHAMP = (
        "aeronca_champ/aeronca_champ.airplane.json",
        0.39,  # median wing loading of comparable models x S (maintainer)
        (0.1294784806772935, 0.9056393264512532, 0.14573613857950724),
    )
    ALBATROS_4 = (
        "albatros_4/albatros_4.airplane.json",
        5.0,  # plan, "Peso 5000 g"
        (1.1311692134091602, 4.064558065525576, 0.29417471214604574),
    )
    BARRACUDA = (
        "barracuda/barracuda.airplane.json",
        1.54,  # median wing loading of comparable models x S (maintainer)
        (0.4023164909750201, 2.457015197486458, 0.16416371729872276),
    )
    BF109_E = (
        "bf109_e/bf109_e.airplane.json",
        0.36,  # DB value; the six 0.75 m warbirds share dimensions (maintainer)
        (0.0957230190752197, 0.7492411231287676, 0.13413742218102967),
    )
    D520_DEWOITINE = (
        "d520_dewoitine/d520_dewoitine.airplane.json",
        0.36,  # DB value; the six 0.75 m warbirds share dimensions (maintainer)
        (0.09476688109185386, 0.7474981146561575, 0.13404662459599262),
    )
    DARDO = (
        "dardo/dardo.airplane.json",
        1.35,  # plan, "PESO (en orden de vuelo): 1350 g"
        (0.36946099131525617, 1.927554320345861, 0.1958035204702476),
    )
    ESTRELA = (
        "estrela/estrela.airplane.json",
        1.7,  # plan, ~74 g/dm2, maintainer
        (0.23151605462, 1.018414, 0.22732999999999998),
    )
    EXTRA_300_EP = (
        "extra_300_ep/extra_300_ep.airplane.json",
        0.75,  # plan, "Flying weight 26.5oz / 750g"
        (0.19197062149999997, 1.0406, 0.18985958664669428),
    )
    F3A_COMPETICION = (
        "f3a_competicion/f3a_competicion.airplane.json",
        4.7,  # DB, unverified; ~70 g/dm2 asked, not answered
        (0.6759957462548665, 1.9485249049007831, 0.37342847542564533),
    )
    FORCE_5 = (
        "force_5/force_5.airplane.json",
        1.22,  # plan, "WEIGHT: 42-44 OZ." (1.19-1.25 kg)
        (0.5724266395037543, 2.527810402831847, 0.2299532119717108),
    )
    FORCE_FOUR = (
        "force_four/force_four.airplane.json",
        0.68,  # plan, 24 oz prototype
        (0.1797914721005986, 1.5527399940193276, 0.11761377164746496),
    )
    FW190_A8 = (
        "fw190_a8/fw190_a8.airplane.json",
        0.35,  # DB value; the six 0.75 m warbirds share dimensions (maintainer)
        (0.09577666253242607, 0.749720419961544, 0.13416719896227158),
    )
    GEE_BEE_R3 = (
        "gee_bee_r3/gee_bee_r3.airplane.json",
        12.0,  # plan's estimated dry weight 26-28 lb (11.8-12.7 kg); no fuel
        (1.287059606197243, 2.640250014911991, 0.5166963370124031),
    )
    KASTAWAY = (
        "kastaway/kastaway.airplane.json",
        0.65,  # median wing loading of comparable models x S (maintainer)
        (0.24415894831438648, 1.4997514240263492, 0.16709797334211204),
    )
    MILES_MAGISTER = (
        "miles_magister/miles_magister.airplane.json",
        0.36,  # DB value; the six 0.75 m warbirds share dimensions (maintainer)
        (0.08159563230371851, 0.7487165429539202, 0.11232509890328313),
    )
    MINI_FUNTANA = (
        "mini_funtana/mini_funtana.airplane.json",
        0.539,  # plan, 19 oz
        (0.20968555679999998, 0.9398, 0.22814871664371625),
    )
    P36_HAWK = (
        "p36_hawk/p36_hawk.airplane.json",
        0.36,  # DB value; the six 0.75 m warbirds share dimensions (maintainer)
        (0.09532716016852054, 0.7638246544032625, 0.13333577980035768),
    )
    P39 = (
        "p39/p39.airplane.json",
        9.5,  # median wing loading of comparable models x S (maintainer)
        (1.0064408524931268, 2.3353239865776505, 0.45949137781802324),
    )
    SNOOPY = (
        "snoopy/snoopy.airplane.json",
        1.474,  # plan, 52.0 oz
        (0.5972707311632537, 3.202277572817502, 0.190562377571955),
    )
    SONAS_40 = (
        "sonas_40/sonas_40.airplane.json",
        2.1,  # median wing loading of comparable models x S (maintainer)
        (0.3637375073024503, 1.4168474017450945, 0.2593836576159867),
    )
    SPIRIT_100 = (
        "spirit_100/spirit_100.airplane.json",
        1.26,  # median wing loading of comparable models x S (maintainer)
        (0.6147868353514252, 2.553729771840085, 0.24506431173279),
    )
    SPRITE = (
        "sprite/sprite.airplane.json",
        1.0,  # median wing loading of comparable models x S (maintainer)
        (0.18980244358684775, 0.9908482738198826, 0.1932739094141681),
    )
    SUPER_TRIDENT = (
        "super_trident/super_trident.airplane.json",
        1.05,  # DB figure; the plan states 0.85 kg WITHOUT R/C equipment, so 1.05 kg is an assumption
        (0.42168247164334927, 2.5332538154891835, 0.16764138961672956),
    )
    ULTRA_MINI_STICK = (
        "ultra_mini_stick/ultra_mini_stick.airplane.json",
        0.35,  # DB, unverified (plugin)
        (0.1503972208444533, 0.831300002110264, 0.18592093571634968),
    )
    VOODOO = (
        "voodoo/voodoo.airplane.json",
        1.16,  # median wing loading of comparable models x S (maintainer)
        (0.5408542135972135, 1.7643736535977261, 0.3212452748241717),
    )
    WINDFREAK = (
        "windfreak/windfreak.airplane.json",
        2.6,  # median wing loading of comparable models x S (maintainer)
        (0.9073078179033027, 2.493476936709209, 0.3652262185601376),
    )
    WRISTOCRAT = (
        "wristocrat/wristocrat.airplane.json",
        0.34,  # plan, 11 to 13 oz (0.312-0.369 kg)
        (0.21277910716807166, 1.4556142295425263, 0.14754900416659267),
    )
    AVISTAR_ELITE = (
        "avistar_elite/avistar_elite.airplane.json",
        3.70,  # gross weight, AIAA 2020-0780 Table 1
        (0.3764702506313111, 1.5878121072598528, 0.23709999999999998),
    )
    ULTRA_STICK_120 = (
        "ultra_stick_120/ultra_stick_120.airplane.json",
        8.95,  # 19.72 lbf, FASER Table 2 (NTRS 20060022541)
        (0.7832835122050638, 1.9305440837919214, 0.4057319999999999),
    )

    # The seven plan comparison models (``PLAN_COMPARISON``, gh-1448): plan-derived documents of the
    # maintainer's plugin (szymansk/da3Dalus-plugins#15), copied as delivered, with the designer's CG mark in ``xyz_ref``
    # (``PLAN_CG_MARKS``); they are computed through the MVP chain like the plan batch (2026-12-25).
    # Each mass and its source are in the README.
    LITTLE_PLANK_III = (
        "little_plank_iii/little_plank_iii.airplane.json",
        0.92,  # plan text
        (0.5171230674974049, 1.5240011960153215, 0.33932562901208835),
    )
    SPECTRE = (
        "spectre/spectre.airplane.json",
        1.42,  # estimate, not from the plan: 21.5 g/dm2 x S (README, ESTIMATED_MASS_SOURCE)
        (0.6583739512267627, 2.347317225007702, 0.28896086089469425),
    )
    STING_RAY = (
        "sting_ray/sting_ray.airplane.json",
        2.948,  # plan, 6-1/2 lb
        (0.49121198558509305, 1.722835143153746, 0.29427885161244216),
    )
    RCM_FLYING_WING = (
        "rcm_flying_wing/rcm_flying_wing.airplane.json",
        1.20,  # estimate, not from the plan (README, ESTIMATED_MASS_SOURCE)
        (0.3004167793662365, 1.1089865180307203, 0.2764295798957913),
    )
    ME_163B = (
        "me_163b/me_163b.airplane.json",
        3.18,  # published dry weight, not on the plan: "7 lbs dry less take-off dolly" (README, PLAN_MASS_SOURCES)
        (0.47896988898927295, 1.5513259498399012, 0.3284756244298975),
    )
    MAGNUM_60 = (
        "magnum_60/magnum_60.airplane.json",
        2.95,  # estimate, not from the plan: STING_RAY's flying weight, rounded (README, ESTIMATED_MASS_SOURCE)
        (0.5281155185850749, 1.7846040114762087, 0.29862835046346625),
    )
    CLOUD_NINER = (
        "cloud_niner/cloud_niner.airplane.json",
        2.95,  # estimate, not from the plan: STING_RAY's flying weight, rounded (README, ESTIMATED_MASS_SOURCE)
        (0.5834811754568252, 1.798308105646947, 0.32623545303144963),
    )

    def __init__(
        self, relative_path: str, mass_kg: float, asb_reference: tuple[float, float, float]
    ) -> None:
        """Bind the geometry copy, the mass and the frozen AeroSandbox reference of the member."""
        self.json_path = REFERENCE_DIR / relative_path
        self.mass_kg = mass_kg
        self.asb_reference = asb_reference

    def wing_name(self, surface_type: str) -> str:
        """The name of the one wing of this type in the copy."""
        wings = json.loads(self.json_path.read_text())["wings"]
        (name,) = [n for n, w in wings.items() if w["surface_type"] == surface_type]
        return name

    @property
    def display_name(self) -> str:
        """The name a person reads: the enum name with the hyphen of ``RV-7``."""
        return "RV-7" if self is FleetMember.RV7 else self.name

    @property
    def fleet_id(self) -> str:
        """The stable identifier of this aircraft in the application: its lower-case display name."""
        return self.display_name.lower()

    @classmethod
    def from_fleet_id(cls, fleet_id: str) -> FleetMember | None:
        """Return the member with this identifier, or ``None`` if the fleet has none."""
        return next((member for member in cls if member.fleet_id == fleet_id), None)

    @property
    def main_wing_name(self) -> str:
        """The name of the main wing."""
        return self.wing_name("main_wing")

    @property
    def tail_name(self) -> str:
        """The name of the surface that trims the pitch: the horizontal tail or the V-tail."""
        wings = json.loads(self.json_path.read_text())["wings"]
        (name,) = [
            n for n, w in wings.items() if w["surface_type"] in ("horizontal_tail", "v_tail")
        ]
        return name

    @property
    def reference(self) -> MainWingProperties:
        """The frozen AeroSandbox reference values of the main wing."""
        s_ref, b_ref, c_mac = self.asb_reference
        return MainWingProperties(s_ref=s_ref, b_ref=b_ref, c_mac=c_mac)


def read_selig_coordinates(path: Path) -> list[list[float]]:
    """Read a Selig ``.dat`` file: an optional name line, then ``x y`` pairs."""
    points: list[list[float]] = []
    for line in path.read_text().splitlines():
        fields = line.split()
        try:
            x, y = (float(field) for field in fields)
        except ValueError:
            continue  # the name line
        points.append([x, y])
    return points


def reference_document(member: FleetMember) -> dict[str, Any]:
    """Load a copy with every airfoil file path resolved into inline coordinates.

    The path is resolved by its file name next to the JSON (the README says why).

    Args:
        member: The aircraft.

    Returns:
        The document as a dict, ready for ``AirplaneGeometry.model_validate``.
    """
    document: dict[str, Any] = json.loads(member.json_path.read_text())
    for wing in document["wings"].values():
        for section in wing["x_secs"]:
            name = Path(section["airfoil"]).name
            section["airfoil"] = {
                "coordinates": read_selig_coordinates(member.json_path.parent / name)
            }
    return document


class MassKind(Enum):
    """What the plan of a plan model states about its weight (the digitising team's reading, gh-1565).

    Attributes:
        PLAN: The plan states a flying weight, a single value or a range.
        PLAN_DRY_ESTIMATE: The plan states only a designer's estimate of the dry weight.
        PLAN_WITHOUT_RC: The plan states the weight without the R/C equipment: no flying weight.
        SERIES_TEMPLATE: The plan states a weight, but the digitising team judges it stock text of
            the plan series (the same figure, engine and battery on every plan of the series); their
            assessment, not a fact of the plan.
        ESTIMATE: The plan states no weight; the fleet's mass is an estimate (``basis`` says how).
        PUBLISHED_DRY: The plan states no weight, but a published source (the magazine article the
            plan belongs to, quoted by a plan archive) states the dry weight; the fleet's mass is
            that figure, rounded. Not an estimate: the figure is quoted, with its URL, in
            ``published_quote`` / ``published_url`` / ``published_kg``.
        UNVERIFIED_DB: The plan states no weight; the fleet's mass is a DB figure nobody has
            confirmed and no estimating rule is on record.
    """

    PLAN = "plan"
    PLAN_DRY_ESTIMATE = "plan_dry_estimate"
    PLAN_WITHOUT_RC = "plan_without_rc"
    SERIES_TEMPLATE = "series_template"
    ESTIMATE = "estimate"
    PUBLISHED_DRY = "published_dry"
    UNVERIFIED_DB = "unverified_db"


_OZ_KG = 0.028349523125
_LB_KG = 0.45359237


class PlanMassSource(BaseModel):
    """What the plan says about the weight of one plan model, and where the fleet's mass comes from.

    The plan quotes are verbatim, in the plan's own language; the surrounding text is English. The
    quote and the location are the digitising team's reading (szymansk/da3Dalus-plugins#51,
    2026-12-25), not re-read from the plan here.

    Attributes:
        kind: What the plan states.
        plan_quote: The plan's words, verbatim; ``None`` where the plan states no weight.
        location: File, sheet and place of the quote; ``None`` with no quote.
        plan_kg: The stated weight as (lower, upper) in kilograms, converted from the plan's unit;
            equal ends for a single value.
        basis: Where the fleet's mass comes from where the plan does not give it.
        published_quote: The published source's words about the weight, verbatim (``PUBLISHED_DRY``
            only).
        published_url: Where the published words were read (``PUBLISHED_DRY`` only).
        published_kg: The published weight in kilograms, converted from the source's unit
            (``PUBLISHED_DRY`` only).
        assessment: The digitising team's judgement ("Einschaetzung"), where it differs from the
            plain reading of the plan.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: MassKind
    plan_quote: str | None = None
    location: str | None = None
    plan_kg: tuple[float, float] | None = None
    basis: str | None = None
    published_quote: str | None = None
    published_url: str | None = None
    published_kg: float | None = None
    assessment: str | None = None

    @model_validator(mode="after")
    def _the_fields_follow_the_kind(self) -> Self:
        """A stated weight has quote, location and kilograms; no stated weight has none of them.

        A published weight has its own quote, URL and kilograms and none of the plan's.
        """
        published = (self.published_quote, self.published_url, self.published_kg)
        if (self.kind is MassKind.PUBLISHED_DRY) != all(p is not None for p in published):
            raise ValueError("quote, URL and kilograms of a published weight belong to its kind")
        if self.kind is not MassKind.PUBLISHED_DRY and any(p is not None for p in published):
            raise ValueError("only a published weight has a published quote, URL or kilograms")
        stated = self.kind not in (
            MassKind.ESTIMATE,
            MassKind.PUBLISHED_DRY,
            MassKind.UNVERIFIED_DB,
        )
        if stated != (
            self.plan_quote is not None and self.location is not None and self.plan_kg is not None
        ):
            raise ValueError("quote, location and plan_kg belong to the kinds that state a weight")
        if not stated and (self.plan_quote or self.location or self.plan_kg):
            raise ValueError("a plan without a weight has no quote, location or kilograms")
        if self.plan_kg is not None and not 0.0 < self.plan_kg[0] <= self.plan_kg[1]:
            raise ValueError("plan_kg is (lower, upper) with 0 < lower <= upper")
        if self.kind not in (MassKind.PLAN, MassKind.SERIES_TEMPLATE) and self.basis is None:
            raise ValueError("a mass that is not the plan's flying weight needs its basis")
        return self


_FULL_WEIGHT_360_G = "Full Weight 360 g"
_SCALE_WARBIRD = "scale warbird"
_RC_NETWORK_MEDIAN = "median wing loading of comparable models of the RC-Network table x S"
_WARBIRD_ASSESSMENT = (
    "the digitising team's assessment (szymansk/da3Dalus-plugins#51): the same weight, motor and "
    "battery on every plan of the series suggest stock text of the series, not a design weight "
    "of this model"
)

# One row per plan model of ``PLAN_BATCH`` and ``PLAN_COMPARISON`` (gh-1565): what its plan states
# about the weight, and the basis of the fleet's ``mass_kg``. The only table of the fleet's mass
# sources of the plan models; ``ESTIMATED_MASS_SOURCE`` is derived from it. The tests check every
# stated weight against ``mass_kg`` (``test_plan_facts.py``).
PLAN_MASS_SOURCES: dict[FleetMember, PlanMassSource] = {
    FleetMember.A6M2_ZERO: PlanMassSource(
        kind=MassKind.SERIES_TEMPLATE,
        plan_quote=_FULL_WEIGHT_360_G,
        location="A6m_Plans.pdf, sheet 1, table",
        plan_kg=(0.36, 0.36),
        assessment=_WARBIRD_ASSESSMENT,
    ),
    FleetMember.AERONCA_CHAMP: PlanMassSource(kind=MassKind.ESTIMATE, basis=_RC_NETWORK_MEDIAN),
    FleetMember.ALBATROS_4: PlanMassSource(
        kind=MassKind.PLAN,
        plan_quote="Peso 5000 g",
        location="albatros_4.pdf, page 1",
        plan_kg=(5.0, 5.0),
    ),
    FleetMember.BARRACUDA: PlanMassSource(kind=MassKind.ESTIMATE, basis=_RC_NETWORK_MEDIAN),
    FleetMember.BF109_E: PlanMassSource(
        kind=MassKind.SERIES_TEMPLATE,
        plan_quote=_FULL_WEIGHT_360_G,
        location="BF109_Plans.pdf, sheet 1",
        plan_kg=(0.36, 0.36),
        assessment=_WARBIRD_ASSESSMENT,
    ),
    FleetMember.D520_DEWOITINE: PlanMassSource(
        kind=MassKind.SERIES_TEMPLATE,
        plan_quote=_FULL_WEIGHT_360_G,
        location='D520_Plans.pdf, sheet 1 (the table is headed "Dewoitine 551")',
        plan_kg=(0.36, 0.36),
        assessment=_WARBIRD_ASSESSMENT,
    ),
    FleetMember.DARDO: PlanMassSource(
        kind=MassKind.PLAN,
        plan_quote="PESO (en orden de vuelo): 1350 g",
        location="Plano-Dardo-Modelhob.pdf, title block",
        plan_kg=(1.35, 1.35),
    ),
    FleetMember.ESTRELA: PlanMassSource(
        kind=MassKind.PLAN,
        plan_quote="POIDS : 1600 \u2013 1800 GR",  # the plan's en dash, verbatim
        location="ESTRELA.pdf, page 1, title block",
        plan_kg=(1.6, 1.8),
    ),
    FleetMember.EXTRA_300_EP: PlanMassSource(
        kind=MassKind.PLAN,
        plan_quote="Flying weight 26.5oz / 750g",
        location="extra_300.pdf, title",
        plan_kg=(0.75, 0.75),
    ),
    FleetMember.F3A_COMPETICION: PlanMassSource(
        kind=MassKind.UNVERIFIED_DB,
        basis="DB figure, origin unconfirmed; its ~70 g/dm2 was raised as a question and is not answered",
    ),
    FleetMember.FORCE_5: PlanMassSource(
        kind=MassKind.PLAN,
        plan_quote="WEIGHT: 42-44 OZ.",
        location="force_5_100in_oz8943_4.pdf",
        plan_kg=(42.0 * _OZ_KG, 44.0 * _OZ_KG),
    ),
    FleetMember.FORCE_FOUR: PlanMassSource(
        kind=MassKind.PLAN,
        plan_quote="total weight 24.0 ozs (prototype)",
        location="force_four.pdf",
        plan_kg=(24.0 * _OZ_KG, 24.0 * _OZ_KG),
    ),
    FleetMember.FW190_A8: PlanMassSource(
        kind=MassKind.SERIES_TEMPLATE,
        plan_quote="Full Weight 350 g",
        location="Fw190_A8_Plan-A0.pdf, sheet 1",
        plan_kg=(0.35, 0.35),
        assessment=_WARBIRD_ASSESSMENT,
    ),
    FleetMember.GEE_BEE_R3: PlanMassSource(
        kind=MassKind.PLAN_DRY_ESTIMATE,
        plan_quote="Estimated weight dry: 26 - 28 pounds",
        location="geebee-r3_redbull_2640mm.pdf, page 1, title block",
        plan_kg=(26.0 * _LB_KG, 28.0 * _LB_KG),
        basis="plan: estimated dry weight 26-28 lb, the fleet's 12.0 kg lies inside it; fuel not added",
    ),
    FleetMember.KASTAWAY: PlanMassSource(kind=MassKind.ESTIMATE, basis=_RC_NETWORK_MEDIAN),
    FleetMember.MILES_MAGISTER: PlanMassSource(
        kind=MassKind.SERIES_TEMPLATE,
        plan_quote=_FULL_WEIGHT_360_G,
        location="Miles_Magister_Plans.pdf, sheet 1",
        plan_kg=(0.36, 0.36),
        assessment=_WARBIRD_ASSESSMENT,
    ),
    FleetMember.MINI_FUNTANA: PlanMassSource(
        kind=MassKind.PLAN,
        plan_quote="19 oz. Weight",
        location="Mini_Funtana_Plans_R3.pdf, title block",
        plan_kg=(19.0 * _OZ_KG, 19.0 * _OZ_KG),
    ),
    FleetMember.P36_HAWK: PlanMassSource(
        kind=MassKind.SERIES_TEMPLATE,
        plan_quote=_FULL_WEIGHT_360_G,
        location="P36_Plans.pdf, sheet 1",
        plan_kg=(0.36, 0.36),
        assessment=_WARBIRD_ASSESSMENT,
    ),
    FleetMember.P39: PlanMassSource(kind=MassKind.ESTIMATE, basis=_RC_NETWORK_MEDIAN),
    FleetMember.SNOOPY: PlanMassSource(
        kind=MassKind.PLAN,
        plan_quote="FLYING WEIGHT : 52.0 OZ.",
        location="snoopy_125in_rcm-498.pdf, sheet 1",
        plan_kg=(52.0 * _OZ_KG, 52.0 * _OZ_KG),
    ),
    FleetMember.SONAS_40: PlanMassSource(kind=MassKind.ESTIMATE, basis=_RC_NETWORK_MEDIAN),
    FleetMember.SPIRIT_100: PlanMassSource(kind=MassKind.ESTIMATE, basis=_RC_NETWORK_MEDIAN),
    FleetMember.SPRITE: PlanMassSource(
        kind=MassKind.ESTIMATE,
        basis="median 53 g/dm2 of the 1.5 cc models of about 1 m of the RC-Network table",
    ),
    FleetMember.SUPER_TRIDENT: PlanMassSource(
        kind=MassKind.PLAN_WITHOUT_RC,
        plan_quote="WEIGHT (WITHOUT R/C EQUIPMENT) 0·85 Kg",
        location="super_trident.pdf, sheet 1",
        plan_kg=(0.85, 0.85),
        basis=(
            "the plan's 0.85 kg is no flying weight; the fleet's 1.05 kg is a DB figure, "
            "0.20 kg above it for the R/C equipment (an assumption, the plan gives no figure for it)"
        ),
    ),
    FleetMember.ULTRA_MINI_STICK: PlanMassSource(
        kind=MassKind.UNVERIFIED_DB, basis="DB figure, origin unconfirmed"
    ),
    FleetMember.VOODOO: PlanMassSource(
        kind=MassKind.ESTIMATE,
        basis="median 21.5 g/dm2 of the unpowered flying wings of the RC-Network comparison table",
    ),
    FleetMember.WINDFREAK: PlanMassSource(
        kind=MassKind.ESTIMATE,
        basis="median 28.8 g/dm2 of the plank flying wings of the RC-Network table x 90.7 dm2",
    ),
    FleetMember.WRISTOCRAT: PlanMassSource(
        kind=MassKind.PLAN,
        plan_quote="WEIGHT 11 TO 13 OZ.",
        location="Wristocrat.pdf",
        plan_kg=(11.0 * _OZ_KG, 13.0 * _OZ_KG),
    ),
    FleetMember.LITTLE_PLANK_III: PlanMassSource(
        kind=MassKind.PLAN,
        plan_quote="Peso in o.d.v.: 920 g",
        location="Little_Plank_III_Plan.pdf, page 1",
        plan_kg=(0.92, 0.92),
    ),
    FleetMember.SPECTRE: PlanMassSource(
        kind=MassKind.ESTIMATE, basis="estimate, not from the plan"
    ),
    FleetMember.STING_RAY: PlanMassSource(
        kind=MassKind.PLAN,
        plan_quote="WEIGHT 6-1/2 LBS.",
        location="sting_ray_rcm-363.pdf, sheet 1",
        plan_kg=(6.5 * _LB_KG, 6.5 * _LB_KG),
    ),
    FleetMember.RCM_FLYING_WING: PlanMassSource(
        kind=MassKind.ESTIMATE,
        basis=(
            "estimate, not from the plan: equipment named on the plan (Graupner Speed 600, 7-cell "
            "1400/1700 mAh flight pack, 270 mAh receiver pack, speed controller, 7x5 propeller; "
            "szymansk/da3Dalus-plugins#15) about 0.8 kg by typical component masses plus about 0.4 kg "
            "airframe for 30.1 dm2; component masses are not plan values. Supporting evidence, not "
            "the basis: Outerzone plan page ID=10583 (https://outerzone.co.uk/plan_details.asp?ID=10583, "
            "Dennis Tapsfield, 44 in, 540 buggy motor) gives a wing loading of about 13 oz per sq ft = "
            "39.7 g/dm2, x 30.1 dm2 = 1.19 kg; page read through a summarising fetch tool, wording not "
            "checked against a scan. Open question: the page gives the plan as RCMplans ref 1258, "
            "this export says 1259"
        ),
    ),
    FleetMember.ME_163B: PlanMassSource(
        kind=MassKind.PUBLISHED_DRY,
        published_quote="7 lbs dry less take-off dolly",
        published_url="https://outerzone.co.uk/plan_details.asp?ID=7303",
        published_kg=7 * _LB_KG,
        basis=(
            'published, not on the plan: "7 lbs dry less take-off dolly" (Outerzone plan page ID=7303, '
            'Me 163B, Model Airplane News, Nov 1976, "For .40 - .60 power", https://outerzone.co.uk/'
            "plan_details.asp?ID=7303), 7 lb = 3.175 kg, rounded to 3.18 kg; dry (no fuel), without the "
            "take-off dolly; quoted by Outerzone from the article; page read through a summarising "
            "fetch tool, wording not checked against a scan; szymansk/da3Dalus-plugins#15"
        ),
    ),
    FleetMember.MAGNUM_60: PlanMassSource(
        kind=MassKind.ESTIMATE,
        basis=(
            "estimate, not from the plan: no engine named on the plan; the '60' of the name read as the "
            ".60 engine class (an inference); taken as the flying weight of STING_RAY (engine class "
            ".49-.61, plan 6-1/2 lb = 2.948 kg), rounded; szymansk/da3Dalus-plugins#15"
        ),
    ),
    FleetMember.CLOUD_NINER: PlanMassSource(
        kind=MassKind.ESTIMATE,
        basis=(
            "estimate, not from the plan: the plan names a K&B .65 Sportster; taken as the flying "
            "weight of STING_RAY (engine class .49-.61, plan 6-1/2 lb = 2.948 kg), rounded; "
            "szymansk/da3Dalus-plugins#15"
        ),
    ),
}

# Members whose mass is an estimate, not a figure of the plan, a measurement or a DB total (gh-1448).
# A golden that depends on the mass (stall speed, minimum-drag speed, minimum-sink speed and every
# speed-based cell; see the header of test_plan_batch_fleet.py) is only as good as this number.
# Derived from ``PLAN_MASS_SOURCES`` (one table, gh-1565) plus the three members that are not plan
# models; the source text is the README's, test_estimated_masses checks the table against it. DB
# values the README calls "unverified" and the plans' own figures are not estimates and are not listed.
ESTIMATED_MASS_SOURCE: dict[FleetMember, str] = {
    FleetMember.JAGUAR: "approx., maintainer 2026-10-14",
    FleetMember.BELEMNITOS: "estimated total mass, maintainer 2026-10-26, exact value after the build",
    FleetMember.RV7: "approx., maintainer 2026-10-25",
    **{
        member: source.basis
        for member, source in PLAN_MASS_SOURCES.items()
        if source.kind in (MassKind.ESTIMATE, MassKind.PLAN_DRY_ESTIMATE) and source.basis
    },
}


# RV-7 has flaps and the DB gives no deflection: the take-off and landing configurations are the
# maintainer's guess (2026-10-26), passed as caller parameters like any design input. The other
# aircraft have no flap, so they take none.
FLAP_DEFLECTIONS_DEG = {
    FleetMember.RV7: {"flap-deflection-takeoff": 15.0, "flap-deflection-landing": 30.0},
}


def flap_values(member: FleetMember) -> dict[str, float]:
    """The flap deflection inputs of this aircraft (empty without flaps)."""
    return dict(FLAP_DEFLECTIONS_DEG.get(member, {}))


def fleet_values(member: FleetMember) -> dict[str, float]:
    """The input values the fleet fixes for this aircraft: its mass and its flap deflections."""
    return {"aircraft-mass": member.mass_kg, **flap_values(member)}


def aircraft_input(member: FleetMember, values: dict[str, float] | None = None) -> AircraftInput:
    """Build the kernel input of a fleet aircraft.

    Args:
        member: The aircraft.
        values: Caller values by canon slug; they replace the fleet's own values of the same slug.

    Returns:
        The geometry document with inline airfoils and the fleet values overlaid with ``values``.
    """
    return AircraftInput.model_validate(
        {
            "airplane": reference_document(member),
            "values": {**fleet_values(member), **(values or {})},
        }
    )


class NamedCgMark(BaseModel):
    """A further mark a plan names besides the model's main mark (gh-1565).

    Attributes:
        name: The plan's label of the mark, verbatim.
        condition: The flight condition or purpose the plan ties it to, if any.
        behind_root_nose_mm: The distance the plan states, in millimetres, behind the nose named in
            ``measured_from`` (the document's root nose where that is ``None``).
        measured_from: The nose the distance is measured from, where it is not the document's root
            nose (the nose of the main wing's first section at y = 0).
        reference_offset_mm: How far behind the document's root nose that other nose lies, in
            millimetres; 0 with no ``measured_from``.
        x_m: The mark in the frame of the document, in metres: root nose + offset + distance; None
            where it is not converted.
        percent_of_root_chord: The mark in per cent of the root chord, where the plan states it so.
        applies_to_exported_geometry: False where the mark belongs to another geometry than the
            exported one (another wing position); such a mark is recorded and never evaluated.
        note: Why the mark is not converted, or any caveat.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    condition: str | None = None
    behind_root_nose_mm: float | None = None
    measured_from: str | None = None
    reference_offset_mm: float = 0.0
    x_m: float | None = None
    percent_of_root_chord: float | None = None
    applies_to_exported_geometry: bool = True
    note: str | None = None

    @model_validator(mode="after")
    def _a_conversion_needs_the_distance_and_a_gap_needs_its_note(self) -> Self:
        """A document x follows from a distance; a mark with no x says why; a foreign one has none."""
        if (self.measured_from is None) != (not self.reference_offset_mm):
            raise ValueError("a reference nose and its offset behind the root nose come together")
        if not self.applies_to_exported_geometry and self.x_m is not None:
            raise ValueError("a mark of another geometry is never converted to the document's x")
        if self.x_m is not None and self.behind_root_nose_mm is None:
            raise ValueError("a document x needs the distance it follows from")
        if self.x_m is None and self.note is None:
            raise ValueError("a mark that is not converted needs its note")
        return self


class PlanCgMark(BaseModel):
    """The centre-of-gravity mark a designer drew on a building plan (gh-1448).

    A mark is the designer's choice for a flying model, not an optimum: a comparison of the
    kernel's neutral point with it asks whether the kernel calls a flying model unstable, nothing
    more. Every x is in the frame of the geometry document, in metres.

    Attributes:
        x_m: The mark; the document's ``xyz_ref`` x of the plugin's export.
        behind_root_nose_mm: The distance behind the nose of the main wing's first section (its root
            leading edge at y = 0), in millimetres; the tests check ``x_m`` against it. It is the
            distance the plan states, except where ``stated_behind_nose_at_fuselage_side_mm`` is given.
        source: The plan text or symbol the mark was read from.
        x_forward_m: The forward limit of the range the plan states, if it states one.
        x_aft_m: The aft limit of that range.
        range_behind_root_nose_mm: The stated range (forward, aft) as the plan gives it, behind the
            root leading edge in millimetres; ``x_forward_m`` and ``x_aft_m`` follow from it.
        stated_behind_nose_at_fuselage_side_mm: Where the plan states the distance behind the nose
            *at the fuselage side* instead of at the centre line: that distance in millimetres. The
            wing's leading edge is swept there, so it differs from ``behind_root_nose_mm`` (which is
            measured from the nose of the first section, at y = 0).
        fuselage_side_y_m: The half-width of the fuselage at the wing, in metres: the y at which the
            plan's distance is measured; given together with the field above.
        model_specific: False where the mark is not a design value of this model: the five warbirds
            carry the identical symbol at the identical sheet position (the digitising team's
            measurement, szymansk/da3Dalus-plugins#51, their assessment: template stock).
        second_sheet_behind_root_nose_mm: Where the second sheet of a template-series plan marks the
            centre of gravity, as (lower, upper) in millimetres behind the root nose; None where
            the sheet has no such mark.
        range_labels: The plan's labels of the forward and the aft end of the stated range.
        named_marks: Further marks the plan names (other conditions, other missions).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    x_m: float
    behind_root_nose_mm: float
    source: str
    x_forward_m: float | None = None
    x_aft_m: float | None = None
    range_behind_root_nose_mm: tuple[float, float] | None = None
    stated_behind_nose_at_fuselage_side_mm: float | None = None
    fuselage_side_y_m: float | None = None
    model_specific: bool = True
    second_sheet_behind_root_nose_mm: tuple[float, float] | None = None
    range_labels: tuple[str, str] | None = None
    named_marks: tuple[NamedCgMark, ...] = ()

    @model_validator(mode="after")
    def _fuselage_side_is_both_or_none(self) -> Self:
        """The distance at the fuselage side and the y it is measured at come together."""
        if (self.stated_behind_nose_at_fuselage_side_mm is None) != (
            self.fuselage_side_y_m is None
        ):
            raise ValueError("the fuselage-side distance needs fuselage_side_y_m, and vice versa")
        return self

    @model_validator(mode="after")
    def _range_is_all_or_nothing(self) -> Self:
        """The range is stated by all three fields or by none, and the mark lies inside it."""
        given = (self.x_forward_m, self.x_aft_m, self.range_behind_root_nose_mm)
        if all(value is None for value in given):
            return self
        if (
            self.x_forward_m is None
            or self.x_aft_m is None
            or self.range_behind_root_nose_mm is None
        ):
            raise ValueError("a stated range needs x_forward_m, x_aft_m and its millimetres")
        slack = 1e-4  # m; the mark and the limits are read separately off the plan, to 0.1 mm
        if not self.x_forward_m - slack <= self.x_m <= self.x_aft_m + slack:
            raise ValueError("the mark lies outside the stated range")
        return self


# The designers' marks of the plan models, 24 of the 28 plan-batch models and the four comparison
# models (szymansk/da3Dalus-plugins#15). Left out on purpose:
# - EXTRA_300_EP (28 % of the mean chord), F3A_COMPETICION (30 %), ULTRA_MINI_STICK (28 %) and P39
#   (25 %, "will be flown out"): the plan has no mark; the plugin assumed one. An assumption is not a
#   designer's choice and must not be compared with.
# MINI_FUNTANA's plan text "Balance Point for Precision 3.12 in" (79.2 mm) is measured behind the nose
# at the fuselage side (the plugin, 2026-12-24); its mark is 82.5 mm behind the nose of the first
# section, at the centre line, because the leading edge is swept 3.3 mm back to the fuselage side.
# x_m is the ``xyz_ref`` x of the plugin's export (the fleet's documents carry it, bauplan-digitalisierung
# 2.8.1, commit dc83662 of szymansk/da3Dalus-plugins, branch claude/plan-models-1798124011).
PLAN_CG_MARKS: dict[FleetMember, PlanCgMark] = {
    FleetMember.AERONCA_CHAMP: PlanCgMark(
        x_m=0.147152,
        behind_root_nose_mm=47.6,
        source='plan text "Balance 1-7/8 in", symbol in the side view',
    ),
    FleetMember.BARRACUDA: PlanCgMark(
        x_m=0.310203,
        behind_root_nose_mm=51.1,
        source='symbol "C.G."',
    ),
    FleetMember.DARDO: PlanCgMark(
        x_m=0.430515,
        behind_root_nose_mm=143.2,
        source=(
            'symbols "MIN." and "MAX." in the side view, re-measured by the digitising team at 400 dpi '
            "(szymansk/da3Dalus-plugins#51, 2026-12-25): 130.8 and 143.8 mm behind the nose of the ROOT "
            "RIB (earlier evaluation 131.0 / 144.1), mid point 137.3 mm. The document's 143.2 mm is "
            "measured behind the wing nose extended to the fuselage centre line (the document's root "
            "nose): the root rib stands at s = 35.4 mm and the nose is swept back 5.70 mm there "
            "(the team's figure; the document's own sweep to its second section is 5.43 mm), so "
            "mid point + 5.70 mm = 143.0 mm, the team's 137.52 + 5.70 = 143.22 mm. The stated range "
            "(36.5 / 41.6 % MAC, about x 0.427 / 0.437 m) is not turned into document x with certainty "
            "(see the README); x_m is the team's own, kept"
        ),
        named_marks=(
            NamedCgMark(
                name="MIN.",
                behind_root_nose_mm=130.8,
                measured_from="root-rib nose (s = 35.4 mm)",
                reference_offset_mm=5.70,
                x_m=0.423795,
                note="forward symbol, 400 dpi re-measurement of the digitising team (szymansk/da3Dalus-plugins#51); not a range of the table",
            ),
            NamedCgMark(
                name="MAX.",
                behind_root_nose_mm=143.8,
                measured_from="root-rib nose (s = 35.4 mm)",
                reference_offset_mm=5.70,
                x_m=0.436795,
                note="aft symbol, 400 dpi re-measurement of the digitising team (szymansk/da3Dalus-plugins#51); not a range of the table",
            ),
        ),
    ),
    FleetMember.ESTRELA: PlanCgMark(
        x_m=0.36284,
        behind_root_nose_mm=75.8,
        source="symbol in the side view",
    ),
    FleetMember.FORCE_5: PlanCgMark(
        x_m=0.374787,
        behind_root_nose_mm=85.7,
        x_forward_m=0.374818,
        x_aft_m=0.387518,
        range_behind_root_nose_mm=(85.7, 98.4),
        source='plan, "C.G. Range"',
    ),
    FleetMember.FORCE_FOUR: PlanCgMark(
        x_m=0.227627,
        behind_root_nose_mm=37.4,
        source='plan, "c.g. range 27% 36%": 27 % (37.4 mm = 27 % of the root chord) is the mark for "10-25 m.p.h. wind 27% with elevators neutral"',
        named_marks=(
            NamedCgMark(
                name="36%",
                condition="5-10 mph, with 5 deg elevator down",
                percent_of_root_chord=36.0,
                note="the aft end of the plan's c.g. range; the team gave per cent only, no millimetres, so it is not converted",
            ),
        ),
    ),
    FleetMember.GEE_BEE_R3: PlanCgMark(
        x_m=0.8208,
        behind_root_nose_mm=158.6,
        source='CG symbol in the side view; the plan text "CG set @ 6.25" from root LE" is 158.75 mm (0.15 mm further aft than the symbol)',
    ),
    FleetMember.KASTAWAY: PlanCgMark(
        x_m=0.257641,
        behind_root_nose_mm=62.4,
        source="symbol in the side view",
    ),
    FleetMember.MINI_FUNTANA: PlanCgMark(
        x_m=0.24371,
        behind_root_nose_mm=82.5,
        stated_behind_nose_at_fuselage_side_mm=79.2,
        fuselage_side_y_m=0.044147,
        source='plan text "Balance Point for Precision 3.12 in" = 79.2 mm behind the nose at the fuselage side; 82.5 mm behind the nose of the first section at y = 0 (the leading edge is swept 3.3 mm back there)',
        named_marks=(
            NamedCgMark(
                name="3.44 Balance Point for 3D",
                condition="3D, with the plan's Extreme 3D Wing & Tube Location",
                behind_root_nose_mm=87.4,
                applies_to_exported_geometry=False,
                note=(
                    "NOT VALID for the exported wing position, never to be evaluated: the 3.44 in apply "
                    'to the "Extreme 3D Wing & Tube Location", another place of the wing in the fuselage. '
                    "They are measured from the wing nose too, but another wing position changes the lever "
                    "arm to the tail and with it the neutral point. The reasoning is the digitising "
                    "team's, not the plan's (szymansk/da3Dalus-plugins#51, 2026-12-25); not converted to "
                    "document x"
                ),
            ),
        ),
    ),
    FleetMember.SNOOPY: PlanCgMark(
        x_m=0.395737,
        behind_root_nose_mm=87.5,
        source="CG symbol",
    ),
    FleetMember.SONAS_40: PlanCgMark(
        x_m=0.344741,
        behind_root_nose_mm=72.4,
        x_forward_m=0.340951,
        x_aft_m=0.348551,
        range_behind_root_nose_mm=(68.6, 76.2),
        source='plan text "CG 2.7 in to 3 in"',
    ),
    FleetMember.SPIRIT_100: PlanCgMark(
        x_m=0.452121,
        behind_root_nose_mm=92.5,
        x_forward_m=0.444642,
        x_aft_m=0.459742,
        range_behind_root_nose_mm=(85.0, 100.1),
        source='plan, "Balance Range"',
    ),
    FleetMember.SPRITE: PlanCgMark(
        x_m=0.260858,
        behind_root_nose_mm=82.5,
        source='symbol "Balance point" in the plan view',
    ),
    FleetMember.SUPER_TRIDENT: PlanCgMark(
        x_m=0.329061,
        behind_root_nose_mm=55.5,
        source='arrow "BALANCE POINT"',
    ),
    FleetMember.VOODOO: PlanCgMark(
        x_m=0.319281,
        behind_root_nose_mm=133.0,
        x_forward_m=0.301717,
        x_aft_m=0.360017,
        range_behind_root_nose_mm=(115.4, 173.7),
        source='filled C.G. symbol 133.0 mm; "Dead safe C.G." 115.4 mm to "Max aft C.G. position" 173.7 mm',
        range_labels=("Dead safe C.G.", "Max aft C.G. position"),
    ),
    FleetMember.WINDFREAK: PlanCgMark(
        x_m=0.331214,
        behind_root_nose_mm=81.2,
        source='symbol "C.G."',
    ),
    FleetMember.WRISTOCRAT: PlanCgMark(
        x_m=0.228318,
        behind_root_nose_mm=53.8,
        source='symbol "CG" in the side view',
    ),
    FleetMember.ALBATROS_4: PlanCgMark(
        x_m=0.551862,
        behind_root_nose_mm=128.2,
        source=(
            'sheet 2, one mark only (ellipse with a cross under "BALANCE RANGE (Centro de gravedad)", '
            "no limits, no numbers); the digitising team re-measured it at 126.8 mm behind the root "
            "nose of the plan (35.4 % of 358.2 mm; cross at x 551.9 mm, plan nose at 425.1 mm, "
            "twice evidenced: side view sheet 2 and plan view sheet 1; szymansk/da3Dalus-plugins#51, "
            "2026-12-25). The export's 128.2 mm is 1.4 mm more because the export's wing nose lies at "
            "423.7 instead of 425.1 mm; xyz_ref (551.86 mm absolute) is right. The width of the ellipse "
            "(115.8 to 137.8 mm) is not a range: the team asked that it not be taken as limits"
        ),
    ),
    FleetMember.MILES_MAGISTER: PlanCgMark(
        x_m=0.156548,
        behind_root_nose_mm=40.5,
        source='mark "CG" on the wing plan view',
    ),
    FleetMember.A6M2_ZERO: PlanCgMark(
        x_m=0.14558,
        behind_root_nose_mm=30.0,
        source='mark "CG" on the wing plan view (about 10.6 % MAC, far forward as on the plan); a second mark in the section view of sheet 2 lies 3.6 to 5.5 mm further aft',
        model_specific=False,
        second_sheet_behind_root_nose_mm=(33.6, 35.5),
    ),
    FleetMember.BF109_E: PlanCgMark(
        x_m=0.173181,
        behind_root_nose_mm=30.0,
        source='mark "CG" on the wing plan view (about 10 % MAC); sheet 2 has no mark',
        model_specific=False,
    ),
    FleetMember.D520_DEWOITINE: PlanCgMark(
        x_m=0.207558,
        behind_root_nose_mm=30.0,
        source="as BF109_E (same plan series); sheet 2 has a mark at about 35.1 to 35.5 mm",
        model_specific=False,
        second_sheet_behind_root_nose_mm=(35.1, 35.5),
    ),
    FleetMember.FW190_A8: PlanCgMark(
        x_m=0.171321,
        behind_root_nose_mm=30.0,
        source="as BF109_E (same plan series); sheet 2 has a mark about 1.3 mm further forward (about 28.7 mm)",
        model_specific=False,
        second_sheet_behind_root_nose_mm=(28.7, 28.7),
    ),
    FleetMember.P36_HAWK: PlanCgMark(
        x_m=0.094103,
        behind_root_nose_mm=30.0,
        source="as BF109_E (same plan series); sheet 2 has a mark at 35.7 mm",
        model_specific=False,
        second_sheet_behind_root_nose_mm=(35.7, 35.7),
    ),
    FleetMember.LITTLE_PLANK_III: PlanCgMark(
        x_m=0.331174,
        behind_root_nose_mm=76.2,
        source='plan text "start with the C.G. 3 in from the wing leading edge": a starting position, no range (the Italian leaflet says 75 mm)',
    ),
    FleetMember.SPECTRE: PlanCgMark(
        x_m=0.582787,
        behind_root_nose_mm=320.8,
        source='symbol "C.G." on the root section; no number and no range in the plan',
    ),
    FleetMember.STING_RAY: PlanCgMark(
        x_m=0.417204,
        behind_root_nose_mm=100.2,
        source="CG symbol (32 % of the root chord); no range in the plan",
    ),
    FleetMember.ME_163B: PlanCgMark(
        x_m=0.388651,
        behind_root_nose_mm=215.4,
        x_forward_m=0.380821,
        x_aft_m=0.396521,
        range_behind_root_nose_mm=(207.6, 223.3),
        source='plan text "C.G. RANGE", two symbols; the document\'s mark is the mid point',
    ),
    FleetMember.RCM_FLYING_WING: PlanCgMark(
        x_m=0.280271,
        behind_root_nose_mm=57.15,
        source='plan text "2-1/4 in IMPORTANT!" from the wing leading edge, with the arrow "C G" in the side view (the arrow itself stands at 59.1 mm); no range in the plan',
    ),
    FleetMember.MAGNUM_60: PlanCgMark(
        x_m=0.46101,
        behind_root_nose_mm=94.2,
        source=(
            "C.G. symbol; 94.2 mm behind the root leading edge (31.3 % of 301.4 mm, the team's "
            "measurement, szymansk/da3Dalus-plugins#15, 2026-12-25); no number printed, no range in the plan"
        ),
    ),
    FleetMember.CLOUD_NINER: PlanCgMark(
        x_m=0.385546,
        behind_root_nose_mm=104.4,
        x_forward_m=0.385498,
        x_aft_m=0.396198,
        range_behind_root_nose_mm=(104.4, 115.1),
        range_labels=("OPTIMUM BALANCE POINT", "REAR BALANCE LIMIT"),
        source=(
            "the plan's two marks in the fuselage side view, behind the wing root leading edge: "
            '"OPTIMUM BALANCE POINT" = first flight, 104.4 mm (the team: 31.4 % c; exported, = xyz_ref) '
            'and "REAR BALANCE LIMIT" = aft limit, 115.1 mm (the team: 34.6 %; not in the document). '
            "The first is the plan's optimum for the first flight, not a forward limit: the plan states "
            "no forward limit, so the range is optimum to rear limit "
            "(szymansk/da3Dalus-plugins#15, 2026-12-25)"
        ),
        named_marks=(
            NamedCgMark(
                name="OPTIMUM BALANCE POINT",
                condition="first flight",
                behind_root_nose_mm=104.4,
                x_m=0.385546,
                percent_of_root_chord=31.4,
                note="the exported mark (xyz_ref); the team's 31.4 % is not 104.4 / 334.5 = 31.2 %, a question to the team",
            ),
            NamedCgMark(
                name="REAR BALANCE LIMIT",
                condition="aft limit",
                behind_root_nose_mm=115.1,
                x_m=0.396198,
                percent_of_root_chord=34.6,
                note="not in the document; the team's 34.6 % is not 115.1 / 334.5 = 34.4 %, a question to the team",
            ),
        ),
    ),
}


class MissionClass(Enum):
    """The mission of a plan model, in the vocabulary of the selection graph's bands.

    The first fifteen are the missions of ``_reversa_sdd/calculations/auswahl/BAENDER.md`` (section
    2, with the German name); the last ones are named by plans or by the maintainer and have **no
    band** in the selection graph (``has_band`` is false), they are not forced onto one.
    """

    TRAINER = "trainer"  # Trainer
    AILERON_TRAINER = "aileron_trainer"  # Querruder-/Kunstflugtrainer
    SPORT = "sport"  # Sport
    AEROBATIC = "aerobatic"  # Kunstflug
    THREE_D = "3d"  # 3D
    SPEED = "speed"  # Speed
    ELECTRIC_GLIDER = "electric_glider"  # Elektrosegler
    SCALE = "scale"  # Scale
    SLOW_FLYER = "slow_flyer"  # Park (maintainer, 2026-12-27: "Park ist slow flyer")
    GLIDER_TRAINER = "glider_trainer"  # Segelflug-Trainer
    THERMAL = "thermal"  # Thermik
    SLOPE = "slope"  # Hang
    THROW_GLIDER = "throw_glider"  # Wurf
    SCALE_GLIDER = "scale_glider"  # Scale-Segler
    # Maintainer, 2026-12-27: a flying wing is a layout, not a mission (it carries the mission it
    # flies: WINDFREAK thermal, ME_163B scale). No plan model is assigned this value; the selection
    # bands still use it. Removing it from the mission classes is step 2 of gh-1620.
    FLYING_WING = "flying_wing"  # Nurfluegel (alle)
    # Named by plans or decided by the maintainer, no band in the selection graph:
    RACER = "racer"  # ESTRELA: "TYPE : RACER"; BAENDER's Speed is pylon/F5B, not asserted to be the same
    LAUNCH_GLIDER = (
        "launch_glider"  # KASTAWAY: "GRENADE LAUNCH GLIDER"; not asserted to be BAENDER's Wurf
    )
    FPV = "fpv"  # first-person-view flying and racing (maintainer, 2026-12-27); no band yet

    @property
    def has_band(self) -> bool:
        """Whether the selection graph has a band for this mission."""
        return self not in (MissionClass.RACER, MissionClass.LAUNCH_GLIDER, MissionClass.FPV)


READ_THROUGH_A_SUMMARISING_TOOL = (
    "page read through a summarising fetch tool, wording not checked against a scan"
)


class ClassBasis(Enum):
    """Which tier of wording a ``mission_class`` rests on.

    Attributes:
        PLAN: The plan's own words (``PlanMission.plan_text``).
        PUBLISHED: The plan is silent and published wording (``PlanMission.published_text``: the
            magazine article, the kit maker, the designer's page, a plan archive's description) gives
            the class.
        ASSESSED: A reasoned assessment after research (gh-1620): ``PlanMission.reasoning`` leads
            from the evidence to the class and ``PlanMission.sources`` name what was read. The
            maintainer's rule (2026-12-27): "Ihr dürft Einschätzungen zu Missionen von Plan
            Modellen machen. Diese aber begründen und eine Recherche vorher durchführen".
    """

    PLAN = "plan"
    PUBLISHED = "published"
    ASSESSED = "assessed"


class PublishedSource(BaseModel):
    """Where published wording about a plan model was read (gh-1565).

    Attributes:
        url: The page.
        publication: The publication or maker the wording belongs to, as far as the page names it.
        read_through: How the page was read; a published quote is only as good as that.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    url: str
    publication: str
    read_through: str = READ_THROUGH_A_SUMMARISING_TOOL


class AssessmentSource(BaseModel):
    """What was read for an assessed class (gh-1620).

    Attributes:
        url: The page, or the plan file where the evidence is the plan itself.
        read: What was read there, in a sentence.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    url: str
    read: str


class PlanMission(BaseModel):
    """What a plan model's sources say about its mission or type (szymansk/da3Dalus-plugins#51, gh-1565).

    Evaluation is per mission (#1565); this is the data basis. There are two tiers of wording, kept
    apart: the **plan's own words** (``plan_text``) and **published wording** from outside the plan
    (``published_text``: the article, the kit maker, the designer, a plan archive). A
    ``mission_class`` needs wording from one of the two tiers and says which in ``class_basis``;
    published wording gives a class only where the plan is silent. An assessment alone never does.

    Attributes:
        plan_text: The plan's words, verbatim in the plan's language; ``None`` where the plan says
            nothing about the type.
        location: Where the text stands; ``None`` with no text.
        published_text: Published words about the type or mission, verbatim; ``None`` where none are
            on record.
        published_source: Where ``published_text`` was read; ``None`` with no published text.
        assessment: The digitising team's judgement ("Einschaetzung", English), where they gave
            one; it is not a statement of the plan.
        mission_class: The mission, only where it follows unambiguously from the words of one tier.
        class_basis: The tier ``mission_class`` rests on; ``None`` with no class.
        reasoning: English, one to three sentences from the evidence to the class; required with
            ``ClassBasis.ASSESSED``, otherwise ``None``.
        sources: What was read for the assessed class, at least one with ``ClassBasis.ASSESSED``.
        nearest_competition_class: Hint only: the nearest present competition class (e.g. ``"F3J"``)
            of an assessed class, free text; step 2 of gh-1620 will type it.
        note: What else the sources have near the topic, or why ``mission_class`` is left ``None``.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    plan_text: str | None = None
    location: str | None = None
    published_text: str | None = None
    published_source: PublishedSource | None = None
    assessment: str | None = None
    mission_class: MissionClass | None = None
    class_basis: ClassBasis | None = None
    reasoning: str | None = None
    sources: tuple[AssessmentSource, ...] = ()
    nearest_competition_class: str | None = None
    note: str | None = None

    @model_validator(mode="after")
    def _a_class_needs_words_of_one_tier(self) -> Self:
        """A mission class rests on the plan's words, on published words or on a reasoned assessment."""
        if (self.plan_text is None) != (self.location is None):
            raise ValueError("plan_text and location come together")
        if (self.published_text is None) != (self.published_source is None):
            raise ValueError("published_text and published_source come together")
        if self.mission_class is None:
            if self.class_basis is not None:
                raise ValueError("a class basis belongs to a mission class")
        elif self.class_basis is None:
            raise ValueError("a mission class names the tier of wording it rests on")
        if self.class_basis is not ClassBasis.ASSESSED:
            if self.reasoning is not None or self.sources or self.nearest_competition_class:
                raise ValueError(
                    "reasoning, sources and a competition class hint belong to an assessed class"
                )
        elif self.reasoning is None or not self.reasoning.strip():
            raise ValueError("an assessed class needs its reasoning")
        elif not self.sources:
            raise ValueError("an assessed class needs at least one source")
        if self.mission_class is None:
            return self
        if self.class_basis is ClassBasis.PLAN and self.plan_text is None:
            raise ValueError("a class on the plan's words needs the plan's words")
        if self.class_basis is ClassBasis.PUBLISHED:
            if self.published_text is None:
                raise ValueError("a class on published words needs the published words")
            if self.plan_text is not None:
                raise ValueError("published words give a class only where the plan is silent")
        return self


_SCALE_BY_USE_RULE = (
    "Maintainer rule (2026-12-27): use takes precedence over prototype, and a model of a real aircraft "
    "is a scale model unless another use is evidenced; none is evidenced here."
)


def _scale_warbird(plan_file: str, aircraft: str, note: str | None = None) -> PlanMission:
    """A small warbird of the plan series, assessed as scale (gh-1620)."""
    return PlanMission(
        assessment=_SCALE_WARBIRD,
        mission_class=MissionClass.SCALE,
        class_basis=ClassBasis.ASSESSED,
        reasoning=(
            f"The plan reproduces the {aircraft}, a real aircraft, in a series of 0.75 m warbird "
            f"plans. {_SCALE_BY_USE_RULE}"
        ),
        sources=(
            AssessmentSource(
                url=plan_file,
                read=f"the plan itself: a {aircraft} model in the plan series, with no other use named",
            ),
        ),
        note="the research found no page for the plan series" if note is None else note,
    )


PLAN_MISSIONS: dict[FleetMember, PlanMission] = {
    FleetMember.A6M2_ZERO: _scale_warbird(
        "A6m_Plans.pdf",
        "Mitsubishi A6M2 Zero",
        note=(
            'the plan has only "Powered Electric" and "Channels 3"; the research found no page '
            "for the plan series"
        ),
    ),
    FleetMember.AERONCA_CHAMP: PlanMission(
        plan_text="PROFILE SINGLE CHANNEL R/C SPORT",
        location="Aeronca_scaled_for_print_.pdf, lower right",
        mission_class=MissionClass.SPORT,
        class_basis=ClassBasis.PLAN,
    ),
    FleetMember.ALBATROS_4: PlanMission(
        assessment="sailplane with a tow coupling",
        note='page 2 has "TOW SYSTEM ... (Remolcador ...)"',
    ),
    FleetMember.BARRACUDA: PlanMission(assessment="sailplane, V-tail"),
    FleetMember.BF109_E: _scale_warbird("BF109_Plans.pdf", "Messerschmitt Bf 109 E"),
    FleetMember.D520_DEWOITINE: _scale_warbird("D520_Plans.pdf", "Dewoitine D.520"),
    FleetMember.DARDO: PlanMission(
        plan_text="F3F-ACROBATICO",
        location="Plano-Dardo-Modelhob.pdf, title block",
        mission_class=MissionClass.SLOPE,
        class_basis=ClassBasis.ASSESSED,
        reasoning=(
            "The plan names the contest class F3F, which the DAeC describes as the slope class "
            "(ten runs of 100 m as fast as possible, hand launch from 3 m/s of wind). "
            "'Acrobatico' is read as a style of flying on the slope, not as a second site."
        ),
        sources=(
            AssessmentSource(
                url="https://www.modellflugimdaec.de/f3-fernlenkflug/f3-segelflug/f3f-segelflug_am_hang/",
                read=(
                    'DAeC class page "F3F - Segelflug am Hang": "10 x 100 m, das ist die '
                    'F3F-Formel", "10 Strecken so schnell wie moeglich geflogen"'
                ),
            ),
        ),
        nearest_competition_class="F3F",
        note=(
            "the earlier note read the combination as two missions (F3F racing, aerobatics) with no "
            "band; the F3F reading was missing. No second source exists for the plan's "
            "'ACROBATICO', so the class is an assessment"
        ),
    ),
    FleetMember.ESTRELA: PlanMission(
        plan_text="TYPE : RACER",
        location="ESTRELA.pdf, page 1, title block",
        mission_class=MissionClass.RACER,
        class_basis=ClassBasis.PLAN,
    ),
    FleetMember.EXTRA_300_EP: PlanMission(
        published_text="Radio control scale aerobatic model.",
        published_source=PublishedSource(
            url="https://outerzone.co.uk/plan_details.asp?ID=3606",
            publication="Outerzone plan page ID=3606: Roger Hardie 2012, 40-1/2 in, AUW 750 g",
        ),
        assessment="aerobatics",
        note=(
            'the plan has only "Extra 300 EP" and "For Brushless outrunner...". No class from the '
            "published wording: it names two missions, scale and aerobatic, and BAENDER has Scale and "
            "Kunstflug as separate missions without a scale-aerobatic one"
        ),
    ),
    FleetMember.F3A_COMPETICION: PlanMission(
        assessment="F3A aerobatics",
        mission_class=MissionClass.AEROBATIC,
        class_basis=ClassBasis.ASSESSED,
        reasoning=(
            "The plan file is named for F3A, the precision aerobatics programme of the DAeC "
            "(prescribed figures presented to a jury, 2 m span and length, at most 5.5 kg). The "
            "model's 1.95 m span fits that format."
        ),
        sources=(
            AssessmentSource(
                url="https://www.modellflugimdaec.de/f3-fernlenkflug/f3-motorkunstflug/",
                read=(
                    'DAeC class page F3A: "vorgegebene Kunstflugfiguren in einer bestimmten '
                    'Reihenfolge (sog. Kunstflugprogramm) einer Jury zu praesentieren", '
                    '"Laenge und Spannweite sind auf 2 m begrenzt"'
                ),
            ),
            AssessmentSource(
                url="f3a_competicion.pdf",
                read='the plan file name; "F3A" is not on the sheet',
            ),
        ),
        nearest_competition_class="F3A",
        note='"F3A" only from the file name (f3a_competicion.pdf), not on the sheet',
    ),
    FleetMember.FORCE_5: PlanMission(
        plan_text="A STANDARD CLASS SAILPLANE",
        location="force_5_100in_oz8943_4.pdf",
        note="a type, not a mission: a standard class sailplane may fly thermal, slope or tasks",
    ),
    FleetMember.FORCE_FOUR: PlanMission(
        plan_text='A 61" SPAN SLOPE SOARER FOR 2 FUNCTION R/C',
        location="force_four.pdf",
        published_text="Radio control slope soarer model for 2 function RC.",
        published_source=PublishedSource(
            url="https://outerzone.co.uk/plan_details.asp?ID=7538",
            publication="Outerzone plan page ID=7538: Chris Foss, Radio Modeller Oct 1968, 61 in, 281.5 sq in",
        ),
        mission_class=MissionClass.SLOPE,
        class_basis=ClassBasis.PLAN,
        note=(
            "the published wording confirms the plan's; the same page also calls it a 'single channel "
            "slope soarer'"
        ),
    ),
    FleetMember.FW190_A8: _scale_warbird("Fw190_A8_Plan-A0.pdf", "Focke-Wulf Fw 190 A-8"),
    FleetMember.GEE_BEE_R3: PlanMission(
        assessment="large scale/sport model",
        mission_class=MissionClass.SCALE,
        class_basis=ClassBasis.ASSESSED,
        reasoning=(
            "The plan reproduces the Gee Bee R-3, a real 1932 racer, at 2.64 m span with an 80 to "
            "110 cc engine. The model is a scale model, not a RACER (that class is the plan-worded "
            "one of ESTRELA); " + _SCALE_BY_USE_RULE
        ),
        sources=(
            AssessmentSource(
                url="geebee-r3_redbull_2640mm.pdf",
                read='the plan itself: a Gee Bee R-3 replica, "Engine range: 80 - 110cc"',
            ),
        ),
        note='the plan has "Engine range: 80 - 110cc"; "sport" follows from no words',
    ),
    FleetMember.KASTAWAY: PlanMission(
        plan_text="GRENADE LAUNCH GLIDER",
        location="Kastaway.pdf, title block",
        published_text="Radio control grenade-launch glider model.",
        published_source=PublishedSource(
            url="https://outerzone.co.uk/plan_details.asp?ID=10533",
            publication="Outerzone plan page ID=10533: Joe Bridi (Bridi Aircraft Design ref 285), 59 in, 380 sq in, 2 channel",
        ),
        mission_class=MissionClass.LAUNCH_GLIDER,
        class_basis=ClassBasis.PLAN,
        note="the published wording confirms the plan's",
    ),
    FleetMember.MILES_MAGISTER: PlanMission(
        assessment="scale model of a trainer prototype",
        mission_class=MissionClass.SCALE,
        class_basis=ClassBasis.ASSESSED,
        reasoning=(
            "The plan reproduces the Miles Magister, a real aircraft. That the prototype was a "
            "trainer does not make the model a TRAINER (the pilot's trainer class); "
            + _SCALE_BY_USE_RULE
        ),
        sources=(
            AssessmentSource(
                url="Miles_Magister_Plans.pdf",
                read="the plan itself: a Miles Magister model in the 0.75 m plan series",
            ),
        ),
    ),
    FleetMember.MINI_FUNTANA: PlanMission(
        plan_text='"Balance Point for Precision" / "for 3D", "Extreme 3D Wing & Tube Location"',
        location="Mini_Funtana_Plans_R3.pdf, side view",
        note="names two missions (precision aerobatics and 3D) with a balance point each; not one class",
    ),
    FleetMember.P36_HAWK: _scale_warbird("P36_Plans.pdf", "Curtiss P-36 Hawk"),
    FleetMember.P39: PlanMission(
        assessment="scale warbird P-39",
        mission_class=MissionClass.SCALE,
        class_basis=ClassBasis.ASSESSED,
        reasoning=(
            "The plan reproduces the Bell P-39, a real warbird, at 2.32 m span. "
            + _SCALE_BY_USE_RULE
        ),
        sources=(
            AssessmentSource(
                url="full_size_pdf_plans.pdf",
                read='the plan itself: a P-39 model, "Wingspan : 2320mm (91")"',
            ),
        ),
        note='the plan has only "Wingspan : 2320mm (91")" (full_size_pdf_plans.pdf)',
    ),
    FleetMember.SNOOPY: PlanMission(
        published_text=("high performance sailplane designed for duration and precision events"),
        published_source=PublishedSource(
            url="https://outerzone.co.uk/plan_details.asp?ID=7972",
            publication="Outerzone plan page ID=7972: Otto Heithecker, RCMplans ref 498, Nov 1972, 125 in, type 'Glider R/C'",
        ),
        assessment="competition thermal sailplane",
        mission_class=MissionClass.THERMAL,
        class_basis=ClassBasis.ASSESSED,
        reasoning=(
            "Duration and precision events are the thermal contest task (a fixed time aloft and a "
            "spot landing, as in F3J). The page adds a light wing loading to 'work marginal lift' "
            "and a contest purpose, and the plan has a tow hook for the launch of that class."
        ),
        sources=(
            AssessmentSource(
                url="https://outerzone.co.uk/plan_details.asp?ID=7972",
                read=(
                    '"Snoopy is a high performance sailplane designed for duration and precision '
                    'events"; "The light wing loading allows me to work marginal lift to the best '
                    'ad-vantage"; "to be competitive in contests"'
                ),
            ),
            AssessmentSource(
                url="https://www.modellflugimdaec.de/f3-fernlenkflug/f3-segelflug/f3j-thermik-segelflug/",
                read=(
                    'DAeC class page "F3J - Thermik Segelflug": a flight of as long as possible '
                    'within a 10-minute window, then "zielgenau auf einem Punkt zu landen", '
                    "launched by electric winch or hand tow"
                ),
            ),
        ),
        nearest_competition_class="F3J",
        note=(
            'no type word on the plan; "CONTEST PERFORMANCE 1971 NATIONALS ..." and the tow hook '
            '"TOWHOOK" are the plan\'s (the page itself does not mention a tow). The earlier note '
            'held that "duration" is a task of thermal and slope contests alike; the maintainer\'s '
            "fact (duration plus precision landing is the thermal task) and the page's own "
            "thermal wording (marginal lift) answer it"
        ),
    ),
    FleetMember.SONAS_40: PlanMission(
        plan_text='A 56" span sports model for 0.36 to 0.46 two stroke engine and 4 function R/C',
        location="sonas_40.pdf, sheet 2",
        mission_class=MissionClass.SPORT,
        class_basis=ClassBasis.PLAN,
    ),
    FleetMember.SPIRIT_100: PlanMission(
        published_text="Versatile Sailplane Performance made affordable",
        published_source=PublishedSource(
            url="https://outerzone.co.uk/plan_details.asp?ID=10312",
            publication="Outerzone plan page ID=10312: Great Planes, Paul Carlson 1991, 99-1/2 in, 946 sq in, type 'Radio control sailplane model'",
        ),
        assessment="thermal sailplane",
        note=(
            'the plan has only "SPIRIT 100", a tow hook and a ballast box. No class from the '
            "published wording: it names no mission"
        ),
    ),
    FleetMember.SPRITE: PlanMission(
        plan_text="BASIC R/C AEROBATIC MODEL FOR 1·5cc DIESEL ENGINES",
        location="SPRITE.pdf, page 2",
        mission_class=MissionClass.AEROBATIC,
        class_basis=ClassBasis.PLAN,
    ),
    FleetMember.SUPER_TRIDENT: PlanMission(
        plan_text="high performance R/C Sailplane kit",
        location="super_trident.pdf, sheet 1, building instructions",
        note="a type, not a mission: a sailplane may fly thermal, slope or tasks",
    ),
    FleetMember.ULTRA_MINI_STICK: PlanMission(
        assessment="sport/aerobatics",
        note='the plan has only "Ultra Stick - 50 % Of 60 Size Ultra Stick" (Ultra_Mini_Stick_WCW.pdf)',
    ),
    FleetMember.VOODOO: PlanMission(
        plan_text="tailless slope soarer for 2 function rc gear",
        location="voodoo.pdf, page 1",
        mission_class=MissionClass.SLOPE,
        class_basis=ClassBasis.PLAN,
        note=(
            'page 2: "Aerobatic flying-wing soarer, for breeze-to-gale!"; the class is the slope '
            "soarer, the flying-wing configuration is the geometry's, not a second mission"
        ),
    ),
    FleetMember.WINDFREAK: PlanMission(
        published_text=(
            '"Glider R/C" (type line); "an advanced flying wing sailplane design that will match the '
            'duration of the best conventional designs"'
        ),
        published_source=PublishedSource(
            url="https://outerzone.co.uk/plan_details.asp?ID=5725",
            publication="Outerzone plan page ID=5725: Rodger Sanders, RCM 11-78 (ref 743), 100 in",
        ),
        mission_class=MissionClass.THERMAL,
        class_basis=ClassBasis.ASSESSED,
        reasoning=(
            "The design goals are duration and glide ratio measured against a conventional "
            "sailplane (the Olympic II) and a tow launch to at least the same altitude, which is the "
            "thermal duration task. The flying wing is the layout, not a second mission."
        ),
        sources=(
            AssessmentSource(
                url="https://outerzone.co.uk/plan_details.asp?ID=5725",
                read=(
                    '"an advanced flying wing sailplane design that will match the duration of the '
                    'best conventional designs"; "Behavior on tow must be stable, predictable, and '
                    'result in launch altitude at least equal to an Olympic II"; "The glide slope '
                    'must be as good as, or better than, an Olympic II"; a builder comment: '
                    '"Thermals well and has an amazing speed range"'
                ),
            ),
        ),
        nearest_competition_class="F3J",
        note=(
            "the recorded assessment was 'slope plank'; the sources give no support for slope (the "
            "page has no word about slope flying, wind or a hill: 'glide slope' is the glide ratio, "
            "and the launch is a tow). The page does not say 'thermal' either, so the class is an "
            "assessment; a plank can also be flown on a slope, which is not excluded, only not "
            "evidenced"
        ),
    ),
    FleetMember.WRISTOCRAT: PlanMission(
        published_text="recommends the Wristocrat as a first R/C aircraft",
        published_source=PublishedSource(
            url="https://www.manualsdir.com/manuals/714660/top-flite-wristcrat.html?page=2",
            publication="Top Flite manual of the Wristocrat (RC-35; the manual spells it Wristcrat), page 2",
        ),
        mission_class=MissionClass.GLIDER_TRAINER,
        class_basis=ClassBasis.PUBLISHED,
        assessment="small sailplane",
        note=(
            'the plan has "RADIO REQUIRED - 2 OR 3 CHANNELS" and "OPTIONAL TOW HOOK"; the class '
            "rests on the maker's manual (page 2): a first R/C aircraft, and the same page calls the "
            'model a flaps-optional "purely 2-channel sailplane"; BAENDER\'s Segelflug-Trainer is '
            "the unpowered trainer"
        ),
    ),
    FleetMember.LITTLE_PLANK_III: PlanMission(
        published_text="Radio control slope soarer, for electric power",
        published_source=PublishedSource(
            url="https://outerzone.co.uk/plan_details.asp?ID=12697",
            publication="Outerzone plan page ID=12697: Chuck Clemans, RC Soaring Digest Apr 2013, 60 in, 812 sq in, type 'Electric Glider R/C'",
        ),
        mission_class=MissionClass.SLOPE,
        class_basis=ClassBasis.PUBLISHED,
        assessment="electric or winch-launched sailplane, plank flying wing",
        note=(
            'no type word on the plan; the plan has "WINCH LAUNCHING", "sensitive to thermals" and '
            '"150W - 200W motor". The published page is the same design by its numbers: span 60 in = '
            "1524 mm is the fleet document's span (1.524 m), 812 sq in = 52.4 dm2 against the document's "
            "51.7 dm2 (1.3 % less). The sentence names slope soaring as the use and electric power as the drive; the "
            "page's type line reads 'Electric Glider R/C' (an Elektrosegler candidate), the class "
            "follows the sentence, not the type line"
        ),
    ),
    FleetMember.SPECTRE: PlanMission(
        published_text="A 92in wingspan powered glider for lightweight single channel radio",
        published_source=PublishedSource(
            url="https://outerzone.co.uk/plan_details.asp?ID=7805",
            publication="Outerzone plan page ID=7805: Don McGovern, Flying Models June 1966, flying wing, elevons; the page continues '.074 to .15 mills' and its type line reads 'IC F/F'",
        ),
        assessment="swept flying wing with a combustion engine",
        note=(
            'the plan has only "FLAP ... to D/T" and a drawn engine. No class from the published '
            "wording: a powered glider with a .074 to .15 combustion engine has no mission of its own "
            "in BAENDER (its Elektrosegler is electric, its other powered missions are aeroplanes)"
        ),
    ),
    FleetMember.STING_RAY: PlanMission(
        published_text="Radio control sport aerobatic model",
        published_source=PublishedSource(
            url="https://outerzone.co.uk/plan_details.asp?ID=8082",
            publication="Outerzone plan page ID=8082: Dean Hawk, RCMplans ref 363, July 1968, 70 in, type 'IC R/C LowWing'",
        ),
        assessment="powered sport model",
        note=(
            'the plan has "POWER .49-.61". No class from the published wording: it names two missions '
            "in one phrase, sport and aerobatic, and BAENDER has Sport and Kunstflug as separate "
            "missions without a combined one (the same rule as DARDO's F3F-ACROBATICO)"
        ),
    ),
    FleetMember.RCM_FLYING_WING: PlanMission(
        plan_text="AN ELECTRIC POWERED SPORT DESIGN",
        location="rcm_flying_wing_1259 plan, title block (szymansk/da3Dalus-plugins#15)",
        mission_class=MissionClass.SPORT,
        class_basis=ClassBasis.PLAN,
    ),
    FleetMember.ME_163B: PlanMission(
        published_text="Scale IC R/C Military Fighter",
        published_source=PublishedSource(
            url="https://outerzone.co.uk/plan_details.asp?ID=7303",
            publication="Outerzone plan page ID=7303: Model Airplane News, Nov 1976, 60 in, 'For .40 - .60 power'",
        ),
        mission_class=MissionClass.SCALE,
        class_basis=ClassBasis.PUBLISHED,
        note=(
            'the plan states no type; its engine statement is ".40 TO .60" (szymansk/da3Dalus-'
            "plugins#15, sheet 2, fuselage side view). The page does not say whether the type line is "
            "the article's own wording or the archive's cataloguing"
        ),
    ),
    FleetMember.MAGNUM_60: PlanMission(
        note="the team's comment gives no plan wording about type or mission (szymansk/da3Dalus-plugins#15)",
    ),
    FleetMember.CLOUD_NINER: PlanMission(
        published_text=".60 - .65 powered sport flier with old-timer appeal",
        published_source=PublishedSource(
            url="https://outerzone.co.uk/plan_details.asp?ID=6543",
            publication="Outerzone plan page ID=6543: Bill Winter, RCMplans ref 1102, Oct 1991, 71 in, type 'IC R/C Cabin', K&B Sportster .65",
        ),
        mission_class=MissionClass.SPORT,
        class_basis=ClassBasis.PUBLISHED,
        note="the team's comment gives no plan wording about type or mission (szymansk/da3Dalus-plugins#15)",
    ),
}
