"""The graph layer over the canon model (ARCHITECTURE ch. 5, 6, 8.13).

Pure structure: which applications a request needs, in which order, which of them are independent,
which method worlds a quantity has. Nothing here evaluates a formula or calls a tool.

Identifiers inside the graph are the canon's qualified ``<namespace>:<slug>`` form. Errors and world
assignments speak the public bare slug.
"""

import itertools
import logging
from collections.abc import Callable, Collection, Mapping, Sequence
from typing import Self

from aero_kernel.canon.model import (
    CanonModel,
    CostClass,
    Formula,
    Quantity,
    WhenTerm,
    WorldsByFact,
)
from aero_kernel.devices import CROW_AILERON_ROLES, CROW_FLAP_ROLES
from aero_kernel.devices import FLAP_ROLES as DEVICE_FLAP_ROLES
from aero_kernel.errors import (
    ErrorCategory,
    KernelError,
    aggregate_upstream,
    display_slug,
    format_world_assignment,
    join_names,
    qualify,
)
from aero_kernel.geometry import AirplaneGeometry
from aero_kernel.schema import QuantityStatus, Reason, ReasonCode
from pydantic import BaseModel, ConfigDict, Field, model_validator

logger = logging.getLogger(__name__)

__all__ = [
    "AILERON_ROLES",
    "ELEVATOR_ROLES",
    "FLAP_ROLES",
    "PENDING_WHEN_TERMS",
    "RUDDER_ROLES",
    "CanonGraph",
    "Edge",
    "GraphModelError",
    "Node",
    "NodeId",
    "NodeOutcome",
    "Produce",
    "Propagated",
    "Read",
    "Resolved",
    "Subtree",
    "WhenFacts",
    "facts_from_geometry",
    "unmet_condition",
]

_FROZEN = ConfigDict(extra="forbid", frozen=True)


class GraphModelError(Exception):
    """The canon model is not a well-formed graph: an internal defect of the model, not of a request.

    The importer's checks should have caught it; the engine reports it as an ``internal`` error.
    """


class NodeId(BaseModel):
    """Identity of a node: one application of one formula.

    Attributes:
        formula: Qualified formula slug, ``<namespace>:<slug>``.
        application: Id of the application within the formula.
    """

    model_config = _FROZEN

    formula: str
    application: str

    def __hash__(self) -> int:
        """Hash by value; stated explicitly because the type checker does not infer pydantic's."""
        return hash((self.formula, self.application))

    @property
    def formula_slug(self) -> str:
        """The public bare slug of the formula, as errors and world assignments write it."""
        return self.formula.partition(":")[2]


class Read(BaseModel):
    """A quantity an application reads through one input parameter.

    Attributes:
        parameter: The formula's input parameter.
        quantity: Qualified slug of the quantity bound to it.
        optional: Whether the parameter is declared ``optional`` by the formula.
    """

    model_config = _FROZEN

    parameter: str
    quantity: str
    optional: bool


class Produce(BaseModel):
    """A quantity an application exposes through one output parameter.

    Attributes:
        parameter: The formula's output parameter.
        quantity: Qualified slug of the quantity it produces.
    """

    model_config = _FROZEN

    parameter: str
    quantity: str


class Node(BaseModel):
    """An application as a graph node (ch. 8.5).

    Attributes:
        id: Identity of the node.
        cost: Cost class of its formula (ch. 8.7).
        when: Geometry condition, or ``None``.
        given: Qualified slugs that must be supplied, empty if none.
        reads: The quantity-bound input parameters; constants are no reads.
        produces: The exposed output parameters; unexposed ones are left out.
        worlds: Method worlds of an uncertain formula, in canon order; empty if certain. With
            ``worlds_by_fact`` the union, until :meth:`Subtree.for_facts` chooses the set.
        worlds_by_fact: The formula's world set per geometry fact (ADR 0031) while it is not
            chosen; ``None`` for a plain world set and on a chosen node.
    """

    model_config = _FROZEN

    id: NodeId
    cost: CostClass
    when: WhenTerm | None
    given: tuple[str, ...]
    reads: tuple[Read, ...]
    produces: tuple[Produce, ...]
    worlds: tuple[str, ...]
    worlds_by_fact: WorldsByFact | None = None


class Resolved(BaseModel):
    """A requested quantity that a node can produce.

    Attributes:
        slug: Qualified slug of the quantity.
        requested: The request's exact spelling of the slug; results and errors echo it.
        quantity: The quantity's canon entry.
        producer: The node whose application produces it; the first one for a quantity with
            several producers.
        producers: Every node that produces it: one, except for a ``per_control_surface``
            quantity, which is the union of its applications.
    """

    model_config = _FROZEN

    slug: str
    requested: str
    quantity: Quantity
    producer: NodeId
    producers: tuple[NodeId, ...]


class Edge(BaseModel):
    """A value edge: a node reads a quantity that another node produces.

    Attributes:
        predecessor: The producing node.
        quantity: Qualified slug of the quantity that flows.
        parameter: The reader's input parameter it is bound to.
    """

    model_config = _FROZEN

    predecessor: NodeId
    quantity: str
    parameter: str


class NodeOutcome(BaseModel):
    """What happened to a node, as far as its successors care (ch. 8.13).

    Attributes:
        status: The node's status.
        error: Why it failed, exactly for status ``error``.
    """

    model_config = _FROZEN

    status: QuantityStatus
    error: KernelError | None = None

    @model_validator(mode="after")
    def _check_error(self) -> Self:
        """Require an error exactly with status ``error``."""
        if (self.status is QuantityStatus.ERROR) != (self.error is not None):
            msg = "an outcome carries an error exactly when its status is error"
            raise ValueError(msg)
        return self


class Propagated(BaseModel):
    """The status a node inherits from the predecessors it reads (ch. 8.13).

    Attributes:
        status: ``error``, ``skipped`` or ``not_applicable``.
        reason: Why, for ``skipped`` and ``not_applicable``.
        error: The ``upstream_failed`` error, for ``error``.
        reword: Builds the same propagation for another quantity; see :meth:`addressed_to`.
    """

    model_config = _FROZEN

    status: QuantityStatus
    reason: Reason | None = None
    error: KernelError | None = None
    reword: Callable[[str], Propagated] = Field(exclude=True, repr=False)

    def addressed_to(self, quantity: str) -> Propagated:
        """Return the same propagation worded for another quantity of the same node.

        A node that produces several requested quantities has one status; each of them is told
        in its own name.

        Args:
            quantity: Slug of the quantity the message is reported for.

        Returns:
            The propagation with ``quantity`` in the error and the reason.
        """
        return self.reword(quantity)


class Subtree(BaseModel):
    """The part of the graph one request needs (ch. 6 steps 2 and 3, K29).

    Attributes:
        requested: The requested quantities that resolved, in request order; a duplicate is
            ``ComputeRequest``'s to reject, so none occurs here.
        errors: The errors of the rejected requested quantities, in request order.
        nodes: The needed nodes in topological order (``layers`` flattened).
        edges: Per node, the value edges it reads through; only what it actually reads.
        leaf_inputs: Qualified slugs of the supplied quantities the nodes read, sorted.
        layers: Nodes grouped so that every node's predecessors lie in earlier layers; the nodes
            of one layer are independent and may run concurrently. Sorted by formula, application.
    """

    model_config = _FROZEN

    requested: tuple[Resolved, ...]
    errors: tuple[KernelError, ...]
    nodes: tuple[Node, ...]
    edges: dict[NodeId, tuple[Edge, ...]]
    leaf_inputs: tuple[str, ...]
    layers: tuple[tuple[NodeId, ...], ...]

    def producer_of(self, slug: str) -> NodeId:
        """Return the node that produces a requested quantity.

        Args:
            slug: Bare or qualified slug of a quantity in ``requested``.

        Returns:
            The producing node.

        Raises:
            KeyError: If the quantity was not requested (or was rejected).
        """
        qualified = qualify(slug)
        for resolved in self.requested:
            if resolved.slug == qualified:
                return resolved.producer
        raise KeyError(slug)

    def producers_of(self, slug: str) -> tuple[NodeId, ...]:
        """Return every node that produces a requested quantity (several for a per-surface value).

        Args:
            slug: Bare or qualified slug of a quantity in ``requested``.

        Raises:
            KeyError: If the quantity was not requested (or was rejected).
        """
        qualified = qualify(slug)
        for resolved in self.requested:
            if resolved.slug == qualified:
                return resolved.producers
        raise KeyError(slug)

    def long_run_nodes(self) -> tuple[NodeId, ...]:
        """Return the nodes of cost class ``minutes``, in order (ch. 8.7).

        The graph decides nothing: the engine skips them when ``include_long_runs`` is off.
        """
        return tuple(node.id for node in self.nodes if node.cost == "minutes")

    def propagate(
        self,
        node: NodeId,
        outcomes: Mapping[NodeId, NodeOutcome],
        *,
        quantity: str,
        status: QuantityStatus,
        world: str | None = None,
    ) -> Propagated | None:
        """Ask whether a node inherits a status from the predecessors it reads (ch. 8.13).

        The graph owns the inheritance (rows 2, 4 and 7 of the status order); the engine owns the
        order between all rows and calls this once per row. Only the predecessors the node reads
        count, an ``optional`` read included: ``optional`` covers an absent supplied value and the
        absent output of a catalogue read (whose producer is ``ok``; gh-1575), never a predecessor's
        status. The
        causes of an error name the quantities the node reads (one per value edge), not the
        quantity its predecessor's own error was reported for.

        Args:
            node: The node.
            outcomes: The outcome of each of its predecessors (others are ignored).
            quantity: Slug of the quantity the status is reported for, used in an error or reason;
                :meth:`Propagated.addressed_to` rewords it for another quantity of the node.
            status: The status asked for: ``error`` (``upstream_failed``), ``skipped``
                (``depends_on_skipped``) or ``not_applicable`` (``depends_on_not_applicable``).
            world: Canonical world assignment string of the evaluation, if any.

        Returns:
            The inherited status, or ``None`` if no read predecessor has it.

        Raises:
            KeyError: If a read predecessor has no outcome.
            ValueError: If ``status`` is ``ok``, which nothing inherits.
        """
        if status is QuantityStatus.OK:
            msg = "status ok is not inherited"
            raise ValueError(msg)
        edges = self.edges[node]
        causes = [
            error.model_copy(update={"quantity": display_slug(edge.quantity)})
            for edge in edges
            if (error := outcomes[edge.predecessor].error) is not None
        ]
        read = [e.quantity for e in edges if outcomes[e.predecessor].status is status]
        if not (causes if status is QuantityStatus.ERROR else read):
            return None
        code = ReasonCode.DEPENDS_ON_SKIPPED
        wording = "skipped"
        if status is QuantityStatus.NOT_APPLICABLE:
            code, wording = ReasonCode.DEPENDS_ON_NOT_APPLICABLE, "not applicable"

        def build(name: str) -> Propagated:
            if status is QuantityStatus.ERROR:
                error = aggregate_upstream(
                    causes,
                    quantity=name,
                    formula=display_slug(node.formula),
                    application=node.application,
                    world=world,
                )
                return Propagated(status=status, error=error, reword=build)
            names = ", ".join(dict.fromkeys(f"`{display_slug(slug)}`" for slug in read))
            message = f"`{name}` reads {names}, which is {wording}."
            return Propagated(
                status=status, reason=Reason(code=code, message=message), reword=build
            )

        return build(quantity)

    def nodes_for(self, slug: str) -> tuple[NodeId, ...]:
        """Return the nodes a requested quantity needs, in topological order.

        Args:
            slug: Bare or qualified slug of a quantity in ``requested``.

        Returns:
            The quantity's own subtree: its producer and everything it reads back to the leaves.

        Raises:
            KeyError: If the quantity was not requested.
        """
        needed = self._closure_of(self.producers_of(slug))
        return tuple(node.id for node in self.nodes if node.id in needed)

    def uncertain_formulas(self, slug: str) -> tuple[str, ...]:
        """Return the uncertain formulas in a requested quantity's subtree (A11).

        Worlds follow value edges, so a formula that reads an uncertain quantity is in the subtree
        like any other; ``embeds`` carry none.

        Args:
            slug: Bare or qualified slug of a quantity in ``requested``.

        Returns:
            Bare formula slugs, sorted.

        Raises:
            KeyError: If the quantity was not requested.
        """
        return self._uncertain_in(self._closure_of(self.producers_of(slug)))

    def world_assignments(self, slug: str) -> tuple[dict[str, str], ...]:
        """Return the Cartesian product of the worlds of a quantity's uncertain formulas (A11).

        Args:
            slug: Bare or qualified slug of a quantity in ``requested``.

        Returns:
            One world per uncertain formula and assignment, formulas sorted by slug, worlds in
            canon order. A quantity with no uncertain formula has the one empty assignment, which
            stands for "no world". Write one with :func:`format_world_assignment`.

        Raises:
            KeyError: If the quantity was not requested.
        """
        formulas = self.uncertain_formulas(slug)
        worlds = self._worlds(formulas)
        return tuple(
            dict(zip(formulas, combination, strict=True))
            for combination in itertools.product(*(worlds[f] for f in formulas))
        )

    def node_assignments(self, node: NodeId) -> tuple[tuple[str | None, dict[str, str]], ...]:
        """Return the assignments a node runs under, each with its canonical key (A11 rule 3).

        The Cartesian product over the uncertain formulas the node depends on (itself included),
        formulas sorted by slug and worlds in canon order. A node that depends on none runs once,
        under the key ``None``, and is shared by all assignments of the quantities that read it.

        Args:
            node: A node of the subtree.

        Returns:
            ``(key, assignment)`` pairs; the key is :func:`format_world_assignment` of the
            assignment, or ``None`` for the one empty assignment.

        Raises:
            KeyError: If the node is not in the subtree.
        """
        formulas = self._uncertain_in(self._closure(node))
        if not formulas:
            return ((None, {}),)
        worlds = self._worlds(formulas)
        assignments = (
            dict(zip(formulas, combination, strict=True))
            for combination in itertools.product(*(worlds[f] for f in formulas))
        )
        return tuple((format_world_assignment(a), a) for a in assignments)

    def assignment_key(self, node: NodeId, assignment: Mapping[str, str]) -> str | None:
        """Restrict a world assignment to the uncertain formulas a node depends on.

        Nodes with the same key compute the same value, so the engine runs them once and shares
        the result across the assignments.

        Args:
            node: A node of the subtree.
            assignment: A full assignment, as returned by :meth:`world_assignments`.

        Returns:
            The canonical string of the restricted assignment, or ``None`` if the node depends on
            no uncertain formula.

        Raises:
            KeyError: If the node is not in the subtree or the assignment lacks a needed formula.
        """
        formulas = self._uncertain_in(self._closure(node))
        if not formulas:
            return None
        return format_world_assignment({formula: assignment[formula] for formula in formulas})

    def _closure_of(self, roots: Sequence[NodeId]) -> set[NodeId]:
        """The nodes and everything they read, transitively."""
        found: set[NodeId] = set()
        for root in roots:
            found |= self._closure(root)
        return found

    def _closure(self, root: NodeId) -> set[NodeId]:
        """The node and everything it reads, transitively."""
        found: set[NodeId] = set()
        pending = [root]
        while pending:
            node = pending.pop()
            if node not in found:
                found.add(node)
                pending.extend(edge.predecessor for edge in self.edges[node])
        return found

    def _worlds(self, formulas: Collection[str]) -> dict[str, tuple[str, ...]]:
        """The worlds of the given uncertain formulas (bare slugs) among the subtree's nodes.

        Raises:
            GraphModelError: If one of them still declares its world set per fact: the set is
                chosen by :meth:`for_facts`, never taken as the union (ADR 0031).
        """
        worlds: dict[str, tuple[str, ...]] = {}
        for node in self.nodes:
            slug = node.id.formula_slug
            if not node.worlds or slug not in formulas:
                continue
            if node.worlds_by_fact is not None:
                msg = (
                    f"the world set of {_label(node.id)} depends on "
                    f"`{node.worlds_by_fact.fact}` and has not been chosen from the aircraft's facts"
                )
                raise GraphModelError(msg)
            worlds[slug] = node.worlds
        return worlds

    def for_facts(self, facts: WhenFacts) -> Subtree:
        """Choose the world set of every node that declares it per fact (ADR 0031, ch. 8.13).

        Args:
            facts: The ``when`` facts of the aircraft (:func:`facts_from_geometry`).

        Returns:
            The same subtree with each such node's ``worlds`` set to the chosen set and its
            declaration cleared; a subtree without one is returned as it is.

        Raises:
            GraphModelError: If a declaration's fact has no implementation yet
                (:data:`PENDING_WHEN_TERMS`): no set may be chosen without it.
        """
        if all(node.worlds_by_fact is None for node in self.nodes):
            return self
        return self.model_copy(update={"nodes": tuple(_chosen(n, facts) for n in self.nodes)})

    def _uncertain_in(self, members: set[NodeId]) -> tuple[str, ...]:
        """The sorted bare slugs of the uncertain formulas among the given nodes."""
        return tuple(
            sorted({n.id.formula_slug for n in self.nodes if n.worlds and n.id in members})
        )


def _chosen(node: Node, facts: WhenFacts) -> Node:
    """The node with its world set chosen from ``facts``; a node without a declaration unchanged."""
    declared = node.worlds_by_fact
    if declared is None:
        return node
    if declared.fact in PENDING_WHEN_TERMS:
        msg = (
            f"the world set of {_label(node.id)} depends on `{declared.fact}`, which has no fact "
            f"yet ({PENDING_WHEN_TERMS[declared.fact]})"
        )
        raise GraphModelError(msg)
    worlds = declared.when_true if facts.holds(declared.fact) else declared.when_false
    logger.debug("world set of %s by %s: %s", _label(node.id), declared.fact, ", ".join(worlds))
    return node.model_copy(update={"worlds": worlds, "worlds_by_fact": None})


def _sort_key(node: NodeId) -> tuple[str, str]:
    """Order nodes by formula slug, then application id."""
    return node.formula, node.application


def _layers(edges: dict[NodeId, tuple[Edge, ...]]) -> tuple[tuple[NodeId, ...], ...]:
    """Group nodes into layers of independent nodes (Kahn's algorithm, deterministic).

    Raises:
        GraphModelError: If the nodes contain a cycle.
    """
    predecessors = {node: {edge.predecessor for edge in held} for node, held in edges.items()}
    layers: list[tuple[NodeId, ...]] = []
    placed: set[NodeId] = set()
    remaining = set(edges)
    while remaining:
        ready = sorted((n for n in remaining if predecessors[n] <= placed), key=_sort_key)
        if not ready:
            raise GraphModelError(_cycle_message(predecessors, remaining))
        layers.append(tuple(ready))
        placed.update(ready)
        remaining.difference_update(ready)
    return tuple(layers)


def _cycle_message(predecessors: dict[NodeId, set[NodeId]], remaining: set[NodeId]) -> str:
    """Name one cycle among the nodes Kahn's algorithm could not place, in data-flow direction."""
    path = [min(remaining, key=_sort_key)]
    while True:
        # every unplaced node has an unplaced predecessor, otherwise it would have been placed
        following = min((p for p in predecessors[path[-1]] if p in remaining), key=_sort_key)
        if following in path:
            cycle = path[path.index(following) :]
            break
        path.append(following)
    flow = [cycle[0], *reversed(cycle[1:]), cycle[0]]
    return "cycle: " + " -> ".join(_label(node) for node in flow)


def _node(namespace: str, slug: str, formula: Formula, application_id: str) -> Node:
    """Build the node of one application."""
    application = formula.application(application_id)
    return Node(
        id=NodeId(formula=f"{namespace}:{slug}", application=application_id),
        cost=formula.cost,
        when=application.when,
        given=application.given or (),
        reads=tuple(
            Read(parameter=parameter, quantity=binding, optional=parameter in formula.optional)
            for parameter, binding in application.bind.items()
            if isinstance(binding, str)
        ),
        produces=tuple(
            Produce(parameter=parameter, quantity=quantity)
            for parameter, quantity in application.produce.items()
            if quantity is not None
        ),
        worlds=formula.worlds,
        worlds_by_fact=formula.worlds_by_fact,
    )


def _label(node: NodeId) -> str:
    """Write a node id as ``<formula>.<application>``, the form of ``embeds``."""
    return f"{node.formula}.{node.application}"


class CanonGraph:
    """The dependency structure of a canon model, built once and shared."""

    def __init__(self, model: CanonModel) -> None:
        """Index the model's applications.

        Args:
            model: The loaded canon model.
        """
        self._model = model
        self._nodes: dict[NodeId, Node] = {}
        for namespace, content in model.namespaces.items():
            for slug, formula in content.formulas.items():
                for application in formula.applications:
                    node = _node(namespace, slug, formula, application.id)
                    self._nodes[node.id] = node
        self._producers = self._index_producers()
        self._check_world_slugs()
        self._check_producers()
        _layers(self._edges_back_from(list(self._nodes)))  # a cycle anywhere is a model defect

    def _index_producers(self) -> dict[str, NodeId]:
        """Map every produced quantity to its producing node.

        A per_control_surface quantity may be produced by several applications of one formula (the
        value is the union of their entries); it is mapped to the first of them and recorded in
        ``self._shared``, so that nothing reads it by accident. Any other second producer is a
        model defect.
        """
        producers: dict[str, NodeId] = {}
        shared: set[str] = set()
        for node in self._nodes.values():
            for produce in node.produces:
                other = producers.setdefault(produce.quantity, node.id)
                if other == node.id:
                    continue
                quantity = self._model.quantity(produce.quantity)
                if (
                    quantity is not None
                    and quantity.type == "per_control_surface"
                    and other.formula == node.id.formula
                ):
                    shared.add(produce.quantity)
                    continue
                msg = f"{produce.quantity} has two producers: {_label(other)} and {_label(node.id)}"
                raise GraphModelError(msg)
        self._shared = frozenset(shared)
        self._all_producers = {
            slug: tuple(
                node.id
                for node in self._nodes.values()
                if any(p.quantity == slug for p in node.produces)
            )
            for slug in shared
        }
        return producers

    def _check_world_slugs(self) -> None:
        """Require the bare slugs of uncertain formulas to be unique: assignments are keyed by them."""
        owners: dict[str, str] = {}
        for node in self._nodes.values():
            if node.worlds:
                other = owners.setdefault(node.id.formula_slug, node.id.formula)
                if other != node.id.formula:
                    msg = (
                        f"uncertain formulas {other} and {node.id.formula} share the slug "
                        f"{node.id.formula_slug}; world assignments could not tell them apart"
                    )
                    raise GraphModelError(msg)

    def _check_producers(self) -> None:
        """Require every computed quantity (role ``derived`` or ``output``) to have a producer."""
        for namespace, content in self._model.namespaces.items():
            for slug, quantity in content.quantities.items():
                qualified = f"{namespace}:{slug}"
                if quantity.role in ("derived", "output") and qualified not in self._producers:
                    msg = f"{qualified} is computed but has no producer"
                    raise GraphModelError(msg)

    @property
    def node_ids(self) -> tuple[NodeId, ...]:
        """The ids of all nodes of the model."""
        return tuple(self._nodes)

    def node(self, node_id: NodeId) -> Node:
        """Return the node with the given id.

        Raises:
            KeyError: If the model has no such application.
        """
        return self._nodes[node_id]

    def subtree(self, quantities: Sequence[str]) -> Subtree:
        """Find the nodes a request needs and order them (ch. 6 steps 2 and 3).

        Only the requested quantities and what they read, back to the supplied leaves, are
        included (K29). Requests that do not resolve are reported in ``errors`` and add no node.

        Args:
            quantities: Requested quantity slugs, bare or qualified.

        Returns:
            The subtree.

        """
        requested: list[Resolved] = []
        errors: list[KernelError] = []
        for slug in quantities:
            resolved = self.resolve(slug)
            if isinstance(resolved, KernelError):
                errors.append(resolved)
            else:
                requested.append(resolved)
        edges = self._edges_back_from([p for r in requested for p in r.producers])
        layers = _layers(edges)
        leaves = {
            read.quantity
            for node in edges
            for read in self._nodes[node].reads
            if read.quantity not in self._producers
        }
        logger.debug(
            "subtree of %d quantities: %d nodes in %d layers",
            len(requested),
            len(edges),
            len(layers),
        )
        return Subtree(
            requested=tuple(requested),
            errors=tuple(errors),
            nodes=tuple(self._nodes[node] for layer in layers for node in layer),
            edges=edges,
            leaf_inputs=tuple(sorted(leaves)),
            layers=layers,
        )

    def _edges_back_from(self, roots: Sequence[NodeId]) -> dict[NodeId, tuple[Edge, ...]]:
        """Walk the value edges back from the roots; return the edges read per reached node."""
        edges: dict[NodeId, tuple[Edge, ...]] = {}
        pending = list(roots)
        while pending:
            node = pending.pop()
            if node in edges:
                continue
            for read in self._nodes[node].reads:
                if read.quantity in self._shared:
                    msg = (
                        f"{read.quantity} has several producers and {_label(node)} reads it; "
                        "nothing may read a per_control_surface quantity"
                    )
                    raise GraphModelError(msg)
            edges[node] = tuple(
                Edge(
                    predecessor=self._producers[read.quantity],
                    quantity=read.quantity,
                    parameter=read.parameter,
                )
                for read in self._nodes[node].reads
                if read.quantity in self._producers
            )
            pending.extend(edge.predecessor for edge in edges[node])
        return edges

    def resolve(self, slug: str) -> Resolved | KernelError:
        """Check a requested slug and find its producing node (ch. 6 step 2, Q38).

        Args:
            slug: Bare or qualified quantity slug, as requested.

        Returns:
            The resolved quantity, or the per-quantity error the request earns: ``unknown_quantity``,
            ``not_requestable`` for an input or target, ``non_scalar_result`` for a quantity that
            is neither a scalar, a per-control-surface value nor a curve (v1).

        """
        qualified = _try_qualify(slug)
        quantity = None if qualified is None else self._model.quantity(qualified)
        if qualified is None or quantity is None:
            return _request_error(
                slug,
                "unknown_quantity",
                ErrorCategory.INVALID_INPUT,
                f"`{slug}` is not a quantity of the canon.",
                "Use a quantity slug from the canon vocabulary.",
            )
        if quantity.role in ("input", "target"):
            return _request_error(
                slug,
                "not_requestable",
                ErrorCategory.INVALID_INPUT,
                f"`{slug}` is a {quantity.role}: it is supplied, not computed.",
                "Pass it in `values` and request a derived or output quantity.",
            )
        if quantity.type not in ("scalar", "per_control_surface", "curve"):
            return _request_error(
                slug,
                "non_scalar_result",
                ErrorCategory.NOT_IMPLEMENTED,
                f"`{slug}` is a {quantity.type}; v1 returns scalar, per-surface and curve quantities only.",
                "Request a scalar, per-surface or curve quantity.",
            )
        # every computed quantity has a producer: the constructor checked it
        producer = self._producers[qualified]
        return Resolved(
            slug=qualified,
            requested=slug,
            quantity=quantity,
            producer=producer,
            producers=self._all_producers.get(qualified, (producer,)),
        )


def _try_qualify(slug: str) -> str | None:
    """Qualify a slug; a malformed one names no quantity, so ``None``."""
    try:
        return qualify(slug)
    except ValueError:
        return None


def _request_error(
    slug: str, code: str, category: ErrorCategory, message: str, hint: str
) -> KernelError:
    """Build the error of one rejected requested quantity."""
    return KernelError(code=code, category=category, quantity=slug, message=message, hint=hint)


# --- application conditions (ch. 8.5) -----------------------------------------------------------


class WhenFacts(BaseModel):
    """The facts of an aircraft's geometry that the closed ``when`` vocabulary asks about.

    Attributes:
        has_aileron: A device acts as aileron, flaperon or elevon.
        has_elevator: A device acts as elevator, elevon, ruddervator or stabilator (an all-moving
            tail, which turns about its axis: decision da3Dalus agent 2026-12-24, gh-1561).
        has_flap: A device acts as flap or flaperon.
        has_horizontal_tail: Some wing has ``surface_type`` ``horizontal_tail`` or ``v_tail`` (a
            V-tail counts as both a horizontal and a vertical tail, ontology D9).
        has_no_aileron: No device acts as aileron, flaperon or elevon (the complement of
            ``has_aileron``; the ``when`` vocabulary has no negation).
        has_rudder: A device acts as rudder or ruddervator.
        has_separate_flap_and_aileron: A flap and a distinct aileron or elevon exist; a flaperon
            counts as neither (D10).
        has_vertical_tail: Some wing has surface_type vertical_tail or v_tail (a V-tail counts
            as both a horizontal and a vertical tail, ontology D9).
    """

    model_config = _FROZEN

    has_aileron: bool
    has_elevator: bool
    has_flap: bool
    has_horizontal_tail: bool
    has_no_aileron: bool
    has_rudder: bool
    has_separate_flap_and_aileron: bool
    has_vertical_tail: bool

    def holds(self, term: WhenTerm) -> bool:
        """Tell whether a ``when`` term holds.

        Args:
            term: A term of the closed vocabulary.

        Returns:
            Its fact.

        Raises:
            ValueError: If the term is in :data:`PENDING_WHEN_TERMS`; it has no fact yet and
                :func:`unmet_condition` reports it as a ``not_implemented`` error instead.
        """
        if term in PENDING_WHEN_TERMS:
            msg = f"the when-term {term} has no fact yet ({PENDING_WHEN_TERMS[term]})"
            raise ValueError(msg)
        return {
            "has_aileron": self.has_aileron,
            "has_elevator": self.has_elevator,
            "has_flap": self.has_flap,
            "has_horizontal_tail": self.has_horizontal_tail,
            "has_no_aileron": self.has_no_aileron,
            "has_rudder": self.has_rudder,
            "has_separate_flap_and_aileron": self.has_separate_flap_and_aileron,
            "has_vertical_tail": self.has_vertical_tail,
        }[term]


# Terms of the closed vocabulary whose fact is not implemented yet, with the ticket that brings it.
PENDING_WHEN_TERMS: Mapping[str, str] = {}
# A V-tail counts as both a horizontal and a vertical tail (ARCHITECTURE ch. 8.5).
_HORIZONTAL_TAIL_TYPES = frozenset({"horizontal_tail", "v_tail"})
_VERTICAL_TAIL_TYPES = frozenset({"vertical_tail", "v_tail"})
AILERON_ROLES = frozenset({"aileron", "flaperon", "elevon"})
# The hinge-moment terms: a device that has a hinge and acts in that role. A stabilator (an all-moving
# tail) acts as an elevator and turns about its real axis, ahead of or at its leading edge (geometry
# format version 6, gh-1544): decision da3Dalus agent 2026-12-24, gh-1561 (scope delegated by the
# maintainer); the term is read by the hinge moments only.
ELEVATOR_ROLES = frozenset({"elevator", "elevon", "ruddervator", "stabilator"})
FLAP_ROLES = DEVICE_FLAP_ROLES
# A butterfly layout (D10) needs a flap and a distinct aileron or elevon; a flaperon is neither.
_BUTTERFLY_FLAP_ROLES = CROW_FLAP_ROLES
_BUTTERFLY_AILERON_ROLES = CROW_AILERON_ROLES
RUDDER_ROLES = frozenset({"rudder", "ruddervator"})


def facts_from_geometry(airplane: AirplaneGeometry) -> WhenFacts:
    """Derive the ``when`` facts of a geometry (ch. 8.5).

    Roles come from ``trailing_edge_device.role`` only, never from a name or a control surface.
    A device is one rib of one wing.

    Args:
        airplane: The aircraft geometry.

    Returns:
        The facts; all false for an aircraft without wings.
    """
    wings = airplane.wings or {}
    devices = [
        ((name, index), x_sec.trailing_edge_device.role)
        for name, wing in wings.items()
        for index, x_sec in enumerate(wing.x_secs)
        if x_sec.trailing_edge_device is not None
    ]
    has_aileron = any(role in AILERON_ROLES for _, role in devices)
    return WhenFacts(
        has_aileron=has_aileron,
        has_elevator=any(role in ELEVATOR_ROLES for _, role in devices),
        has_flap=any(role in FLAP_ROLES for _, role in devices),
        has_horizontal_tail=any(
            wing.surface_type in _HORIZONTAL_TAIL_TYPES for wing in wings.values()
        ),
        has_no_aileron=not has_aileron,
        has_rudder=any(role in RUDDER_ROLES for _, role in devices),
        has_separate_flap_and_aileron=any(
            flap_role in _BUTTERFLY_FLAP_ROLES
            and aileron_role in _BUTTERFLY_AILERON_ROLES
            and flap != aileron
            for flap, flap_role in devices
            for aileron, aileron_role in devices
        ),
        has_vertical_tail=any(wing.surface_type in _VERTICAL_TAIL_TYPES for wing in wings.values()),
    )


def unmet_condition(
    node: Node, facts: WhenFacts, supplied: Collection[str]
) -> Reason | KernelError | None:
    """Check a node's ``when`` and ``given`` conditions (row 1 of the status order, ch. 8.13).

    A ``when`` term that has facts is checked first, then ``given``; a ``when`` term without a fact
    yet comes last, because an unmet ``given`` makes the application not exist whatever that fact
    would say.

    Args:
        node: The application's node.
        facts: The geometry facts of the aircraft.
        supplied: Slugs (bare or qualified) of the input and target values that were supplied.

    Returns:
        ``condition_not_met`` or ``not_given`` with a message naming the term or the missing
        slugs; a ``not_implemented`` error if the ``when`` term has no fact yet
        (:data:`PENDING_WHEN_TERMS`); or ``None`` if the application exists.
    """
    pending = node.when in PENDING_WHEN_TERMS
    if node.when is not None and not pending and not facts.holds(node.when):
        return Reason(
            code=ReasonCode.CONDITION_NOT_MET,
            message=f"The aircraft does not satisfy `{node.when}`.",
        )
    given = {qualify(slug) for slug in supplied}
    missing = [slug for slug in node.given if slug not in given]
    if missing:
        names = join_names([f"`{display_slug(slug)}`" for slug in missing])
        verb = "was" if len(missing) == 1 else "were"
        return Reason(code=ReasonCode.NOT_GIVEN, message=f"{names} {verb} not supplied.")
    if node.when is not None and pending:
        return KernelError(
            code=ErrorCategory.NOT_IMPLEMENTED.value,
            category=ErrorCategory.NOT_IMPLEMENTED,
            formula=node.id.formula,
            application=node.id.application,
            message=f"The condition `{node.when}` cannot be evaluated yet.",
            hint=f"Its fact is not implemented ({PENDING_WHEN_TERMS[node.when]}).",
        )
    return None
