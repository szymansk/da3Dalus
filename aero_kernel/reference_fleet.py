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
        5.0,  # DB, unverified (plugin)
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
        1.35,  # DB, unverified (plugin)
        (0.36946099131525617, 1.927554320345861, 0.1958035204702476),
    )
    ESTRELA = (
        "estrela/estrela.airplane.json",
        1.7,  # plan, ~74 g/dm2, maintainer
        (0.23151605462, 1.018414, 0.22732999999999998),
    )
    EXTRA_300_EP = (
        "extra_300_ep/extra_300_ep.airplane.json",
        0.75,  # DB, unverified (plugin)
        (0.19197062149999997, 1.0406, 0.18985958664669428),
    )
    F3A_COMPETICION = (
        "f3a_competicion/f3a_competicion.airplane.json",
        4.7,  # DB, unverified; ~70 g/dm2 asked, not answered
        (0.6759957462548665, 1.9485249049007831, 0.37342847542564533),
    )
    FORCE_5 = (
        "force_5/force_5.airplane.json",
        1.22,  # DB, unverified (plugin)
        (0.5724266395037543, 2.527810402831847, 0.2299532119717108),
    )
    FORCE_FOUR = (
        "force_four/force_four.airplane.json",
        0.68,  # DB, unverified (plugin)
        (0.1797914721005986, 1.5527399940193276, 0.11761377164746496),
    )
    FW190_A8 = (
        "fw190_a8/fw190_a8.airplane.json",
        0.35,  # DB value; the six 0.75 m warbirds share dimensions (maintainer)
        (0.09577666253242607, 0.749720419961544, 0.13416719896227158),
    )
    GEE_BEE_R3 = (
        "gee_bee_r3/gee_bee_r3.airplane.json",
        12.0,  # plan's estimated dry weight 26-27 lb (maintainer); no fuel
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
        0.539,  # DB, unverified (plugin)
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
        1.474,  # DB, unverified (plugin)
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
        1.05,  # DB, unverified (plugin)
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
        0.34,  # DB, unverified (plugin)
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

    # The four plan comparison models (``PLAN_COMPARISON``, gh-1448): plan-derived documents of the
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
        1.41,  # estimate, not from the plan: 21.5 g/dm2 x S (README, ESTIMATED_MASS_SOURCE)
        (0.6552897179635295, 2.333430867691835, 0.2892140603289751),
    )
    STING_RAY = (
        "sting_ray/sting_ray.airplane.json",
        2.948,  # plan, 6-1/2 lb
        (0.4910887102509615, 1.7228315437755268, 0.29422672794769544),
    )
    RCM_FLYING_WING = (
        "rcm_flying_wing/rcm_flying_wing.airplane.json",
        1.20,  # estimate, not from the plan (README, ESTIMATED_MASS_SOURCE)
        (0.3004167793662365, 1.1089865180307203, 0.2764295798957913),
    )
    ME_163B = (
        "me_163b/me_163b.airplane.json",
        2.90,  # estimate, not from the plan: STING_RAY's flying weight, same engine class (README, ESTIMATED_MASS_SOURCE)
        (0.47896988898927295, 1.5513259498399012, 0.3284756244298975),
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


# Members whose mass is an estimate, not a figure of the plan, a measurement or a DB total (gh-1448).
# A golden that depends on the mass (stall speed, minimum-drag speed, minimum-sink speed and every
# speed-based cell; see the header of test_plan_batch_fleet.py) is only as good as this number.
# The source text is the README's; test_estimated_masses checks the table against it. DB values
# the README calls "unverified" are not estimates and are not listed here.
ESTIMATED_MASS_SOURCE: dict[FleetMember, str] = {
    FleetMember.JAGUAR: "approx., maintainer 2026-10-14",
    FleetMember.BELEMNITOS: "estimated total mass, maintainer 2026-10-26, exact value after the build",
    FleetMember.RV7: "approx., maintainer 2026-10-25",
    FleetMember.AERONCA_CHAMP: "median wing loading of comparable models of the RC-Network table x S",
    FleetMember.BARRACUDA: "median wing loading of comparable models of the RC-Network table x S",
    FleetMember.GEE_BEE_R3: "plan: estimated dry weight 26-27 lb (maintainer); fuel not added",
    FleetMember.KASTAWAY: "median wing loading of comparable models of the RC-Network table x S",
    FleetMember.P39: "median wing loading of comparable models of the RC-Network table x S",
    FleetMember.SONAS_40: "median wing loading of comparable models of the RC-Network table x S",
    FleetMember.SPIRIT_100: "median wing loading of comparable models of the RC-Network table x S",
    FleetMember.SPRITE: "median 53 g/dm2 of the 1.5 cc models of about 1 m of the RC-Network table",
    FleetMember.VOODOO: "median 21.5 g/dm2 of the unpowered flying wings of the RC-Network comparison table",
    FleetMember.WINDFREAK: "median 28.8 g/dm2 of the plank flying wings of the RC-Network table x 90.7 dm2",
    FleetMember.SPECTRE: "estimate, not from the plan",
    FleetMember.ME_163B: (
        "estimate, not from the plan: the plan names the engine class .40 to .60 glow "
        "(szymansk/da3Dalus-plugins#15); taken as the flying weight of STING_RAY, the fleet "
        "member of the same engine class (.49-.61) whose plan states 6-1/2 lb (2.948 kg), rounded"
    ),
    FleetMember.RCM_FLYING_WING: (
        "estimate, not from the plan: equipment named on the plan (Graupner Speed 600, 7-cell "
        "1400/1700 mAh flight pack, 270 mAh receiver pack, speed controller, 7x5 propeller; "
        "szymansk/da3Dalus-plugins#15) about 0.8 kg by typical component masses plus about 0.4 kg "
        "airframe for 30.1 dm2; component masses are not plan values"
    ),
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
        source="symbols MIN. and MAX. in the side view; the stated range (36.5 / 41.6 % MAC, about x 0.427 / 0.437 m) is not turned into document x with certainty (see the README)",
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
        source="plan; a second mark at 36 % chord applies with 5 deg elevator trim at 5 to 10 mph",
    ),
    FleetMember.GEE_BEE_R3: PlanCgMark(
        x_m=0.8208,
        behind_root_nose_mm=158.6,
        source="CG symbol in the side view",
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
        source='filled C.G. symbol; "Dead safe" to "Max aft"',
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
        source='sheet 2, "Balance range" symbol; only one point was read',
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
    ),
    FleetMember.BF109_E: PlanCgMark(
        x_m=0.173181,
        behind_root_nose_mm=30.0,
        source='mark "CG" on the wing plan view (about 10 % MAC)',
    ),
    FleetMember.D520_DEWOITINE: PlanCgMark(
        x_m=0.207558,
        behind_root_nose_mm=30.0,
        source="as BF109_E (same plan series)",
    ),
    FleetMember.FW190_A8: PlanCgMark(
        x_m=0.171321,
        behind_root_nose_mm=30.0,
        source="as BF109_E (same plan series)",
    ),
    FleetMember.P36_HAWK: PlanCgMark(
        x_m=0.094103,
        behind_root_nose_mm=30.0,
        source="as BF109_E (same plan series)",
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
        source='plan text "2-1/4 in IMPORTANT!" from the wing leading edge; no range in the plan',
    ),
}
