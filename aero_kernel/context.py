"""What the engine hands a formula (ARCHITECTURE ch. 8.12).

``Inputs`` is the ``x`` of a formula, ``Context`` its ``ctx``. Nothing else reaches a formula: no
cache, no request, no global.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from aero_kernel.canon.model import Default
from aero_kernel.components import Components
from aero_kernel.geometry import AirplaneGeometry
from aero_kernel.rules import Rules
from aero_kernel.schema import KernelWarning, Polar
from aero_kernel.solvers.atmosphere import AtmosphereAdapter
from aero_kernel.solvers.avl import AvlAdapter
from aero_kernel.solvers.geometry import GeometryAdapter
from aero_kernel.solvers.opti import OptiAdapter
from pydantic import BaseModel, ConfigDict, Field, JsonValue

__all__ = ["Absent", "Context", "Inputs", "OfferedDefault", "Solvers", "Value"]

# The values that flow between nodes: a scalar in the canon unit of its quantity, the geometry, a
# polar or the fitted components.
# A new quantity type adds its class here when the first formula needs it (ch. 8.12).
Value = float | AirplaneGeometry | Polar | Components

# ``x`` of a formula: value per canon parameter name; ``None`` only for an absent ``optional`` input.
Inputs = Mapping[str, Value | None]


class Absent(BaseModel):
    """The absent outcome of a catalogue read (ch. 8.5, 8.11; gh-1575).

    A world-free catalogue read returns it for an output its canon entry lists in ``optional:``
    when the pushed components do not carry the field: not zero, not an error, never estimated. The
    engine turns it into ``not_applicable`` / ``not_given`` for a direct request, ``None`` for a
    reader that lists the parameter in ``optional:`` and ``missing_input`` for any other reader.

    Attributes:
        datum: Where the value would be in the input, ``components.<part>.<field>``.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    datum: str = Field(min_length=1)


KEY_MARK = "#"
"""Joins a parameter or qualified slug and the key of a keyed default: ``u_cell#lihv``."""


@dataclass(frozen=True)
class OfferedDefault:
    """The canon default a formula may take for an absent optional parameter (ch. 8.11, 8.12).

    Attributes:
        slug: The qualified slug of the bound quantity.
        default: Its entry in the canon's ``defaults.yaml``.
        datum: Where the absent value would be in the input.
    """

    slug: str
    default: Default
    datum: str


# Canon tool codes of formulas that call no adapter: pure relations and plain input reads (ch. 8.8).
_PURE_TOOLS = frozenset({"APP", "KAT", "APC"})

# Canon tool codes whose adapter carries another code: AeroBuildup (``AB``) is run by the OPT adapter,
# which owns every AeroBuildup call of the kernel (ADR 0022); a second adapter would be a second producer.
_ADAPTER_CODE = {"AB": "OPT"}


@dataclass(frozen=True)
class Solvers:
    """The solver adapters a formula may use (ch. 8.8); one attribute per adapter.

    A frozen dataclass rather than a Pydantic model: it holds adapters, which are code. An
    adapter is added with the first formula that needs it (ADR 0021).

    Attributes:
        atmosphere: The ATM adapter (exact ISA density).
        opti: The OPT adapter (the stall problem, IPOPT over AeroBuildup).
        avl: The AVL adapter (the neutral point).
        geometry: The GEO adapter (the reference values of the main wing, AeroSandbox's).
        rules: The rule parameters of the call (the canon's, with the caller's overrides); the
            adapters that read one share this object, so the provenance declares every use.
    """

    atmosphere: AtmosphereAdapter
    opti: OptiAdapter
    avl: AvlAdapter
    geometry: GeometryAdapter
    rules: Rules

    def settings_of(self, tool: str) -> dict[str, JsonValue]:
        """Return the solver settings of the adapter of a canon tool code (``solver_settings``).

        Args:
            tool: The canon tool code of a formula, e.g. ``OPT``.

        Returns:
            Name -> value; empty for a tool whose adapter fixes no setting, and for a pure tool.
        """
        code = _ADAPTER_CODE.get(tool, tool)
        for adapter in (self.atmosphere, self.opti, self.avl, self.geometry):
            if code == adapter.tool:
                return adapter.settings()
        return {}

    def tool_versions_of(self, tool: str) -> dict[str, str]:
        """Return the installed versions of the distributions a canon tool code relies on.

        Feeds ``Provenance.tool_versions`` and the cache key (ch. 8.4). A plain read or a pure
        formula (``APP``, ``KAT``, ``APC``) uses no tool and has none.

        Args:
            tool: The canon tool code of a formula, e.g. ``ATM``.

        Returns:
            Distribution name -> version; empty for a pure tool.

        Raises:
            ValueError: If the tool needs an adapter that does not exist yet; an empty answer
                there would claim a version-free result (ADR 0020).
        """
        if tool in _PURE_TOOLS:
            return {}
        code = _ADAPTER_CODE.get(tool, tool)
        for adapter in (self.atmosphere, self.opti, self.avl, self.geometry):
            if code == adapter.tool:
                return dict(adapter.tool_versions())
        msg = f"no solver adapter for the tool {tool}"
        raise ValueError(msg)


class Context:
    """The context of one formula call."""

    def __init__(
        self,
        *,
        origin: str,
        solvers: Solvers,
        world: str | None = None,
        relations: Mapping[str, Callable[..., object]] | None = None,
        defaults: Mapping[str, OfferedDefault] | None = None,
        taken: list[str] | None = None,
    ) -> None:
        """Create the context of one node.

        Args:
            origin: Slug of the quantity that warnings of this call are reported against.
            solvers: The solver adapters of the call.
            world: The method world this formula runs in, for a formula with worlds (ch. 8.13).
            relations: The relations of the formula's ``embeds``, by the embed item
                (``<namespace>:<slug>.<application-id>``); the engine builds it from the canon.
            defaults: The canon defaults the formula may take, by parameter name: those of its
                absent optional parameters whose quantity has one (ch. 8.11).
            taken: The list the parameters whose default was taken are recorded in; a scratch
                context shares its parent's, so that a default taken there counts as taken.
        """
        self._origin = origin
        self.solvers = solvers
        self.world = world
        self._relations = dict(relations or {})
        self._embedded: list[str] = []
        self._warnings: list[KernelWarning] = []
        self._defaults = dict(defaults or {})
        self._taken = [] if taken is None else taken
        self._declared: set[str] = set()  # the parameters whose take this context declared

    def default(self, parameter: str, key: str | None = None) -> float:
        """Take the canon default of an absent optional parameter (ch. 8.11, 8.12; ADR 0020).

        Called by the formula only where its route uses the value, so that a default is claimed only
        when it is used. The take is recorded (the engine puts it in ``provenance.defaults_used`` and
        logs it) and declared once per context by the ``notice`` ``catalogue_default_used``, which
        names the datum, the value and its source.

        A keyed default (``keyed_by``/``by_key``, e.g. the cell voltage by chemistry) takes the value
        of ``key``; without a key it takes the plain ``value``.

        Args:
            parameter: The formula's parameter name.
            key: The key of a keyed default (the battery chemistry), or ``None`` if none is given.

        Returns:
            The default value, in the canon unit of the quantity.

        Raises:
            KeyError: If no default is offered for the parameter: it is present, not optional, or
                its quantity has no default; or the default has no value for ``key`` (a defect of
                the formula or of the canon, never a user error).
        """
        if parameter not in self._defaults:
            msg = f"no canon default is offered for the parameter {parameter!r}"
            raise KeyError(msg)
        offered = self._defaults[parameter]
        default, quantity = offered.default, offered.slug.partition(":")[2]
        if key is not None and key not in default.by_key:
            msg = f"the canon default of {quantity!r} has no value for the key {key!r}"
            raise KeyError(msg)
        value = default.value if key is None else default.by_key[key]
        taken = parameter if key is None else f"{parameter}{KEY_MARK}{key}"
        if taken not in self._taken:
            self._taken.append(taken)
        if taken not in self._declared:
            self._declared.add(taken)
            detail: dict[str, JsonValue] = {
                "datum": offered.datum,
                "quantity": quantity,
                "value": value,
                "unit": default.unit,
                "source": default.source,
            }
            if key is not None:
                detail["key"] = key
            keyed = "" if key is None else f" for {default.keyed_by} `{key}`"
            self.warn(
                "catalogue_default_used",
                f"`{offered.datum}` is not given; the canon default {value} {default.unit} "
                f"of `{quantity}`{keyed} is used ({default.source}).",
                detail,
            )
        return value

    @property
    def defaults_taken(self) -> tuple[str, ...]:
        """The parameters whose canon default was taken, in order of first take."""
        return tuple(self._taken)

    def embedded(self, item: str) -> Callable[..., object]:
        """Return the relation of an embedded application and record the request (ch. 8.12).

        Args:
            item: The embed item, ``<namespace>:<slug>.<application-id>``, as the canon lists it.

        Returns:
            The relation, a plain function over parameter names.

        Raises:
            KeyError: If the formula does not embed ``item`` (a defect of the formula, never a
                user error: the embedding tests compare the requests with the canon's ``embeds``).
        """
        if item not in self._relations:
            msg = f"the formula does not embed {item!r}"
            raise KeyError(msg)
        if item not in self._embedded:
            self._embedded.append(item)
        return self._relations[item]

    @property
    def embedded_requests(self) -> tuple[str, ...]:
        """The embed items requested so far, in order of first request."""
        return tuple(self._embedded)

    def warn(self, code: str, message: str, detail: dict[str, JsonValue] | None = None) -> None:
        """Report a value with a caveat; the severity follows from the closed warning table.

        Args:
            code: Code from the warning catalogue.
            message: The caveat, in natural language.
            detail: Structured values the warning carries.

        Raises:
            ValueError: If the code is not in the catalogue (the engine reports it as ``internal``).
        """
        self._warnings.append(KernelWarning.of(code, message, origin=self._origin, detail=detail))

    def scratch(self) -> Context:
        """A context with the same solvers, relations and world and its own, empty warnings.

        For a formula that runs the same code as other formulas at many states and reports what it found
        as one summary (``mass-envelope``: the warnings of its curve samples). Requests for embedded
        relations are recorded on the scratch context, not on this one.
        """
        return Context(
            origin=self._origin,
            solvers=self.solvers,
            world=self.world,
            relations=self._relations,
            defaults=self._defaults,
            taken=self._taken,
        )

    @property
    def warnings(self) -> tuple[KernelWarning, ...]:
        """The warnings reported so far, in order."""
        return tuple(self._warnings)
