"""DALA field analysis (Phases 2-4): satellite indices, weather, FAO-56 water balance.

Numerical modules (``fao56``, ``crops``, ``waterbalance``, ``indices``, ``zonal``, ``drought``,
``soil``) are pure and deterministic: they take numbers and return numbers, with no network, no
logging of inputs and no clock. Provider clients live in ``providers/``; orchestration in
``service``. Explanation text is produced only in ``service`` from returned values.
"""

ENGINE_VERSION = "dala-fa-0.2.0"
