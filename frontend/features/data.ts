"use client";

import { useApi } from "@/lib/api";
import { useApp } from "@/lib/store";
import type { BalanceData, CarryoverData, Envelope, FlowData, ForecastData, Geography, OverviewData, RegionsData, ReservoirData, RiskData, SeasonsData } from "@/lib/types";

export const useOverview = () => useApi<Envelope<OverviewData>>("/overview");
export const useFlow = () => useApi<Envelope<FlowData>>("/water/flow");
export const useSeasons = () => useApi<Envelope<SeasonsData>>("/water/seasons");
export const useReservoirs = () => useApi<Envelope<ReservoirData>>("/water/reservoirs");
export const useCarryover = () => useApi<Envelope<CarryoverData>>("/water/carryover");
export const useBalance = () => useApi<Envelope<BalanceData>>("/electricity/balance");
export const useRegions = () => useApi<Envelope<RegionsData>>("/electricity/regions");
export const useGeography = () => useApi<Geography>("/geography");
export function useRisk() {
  const scenario = useApp((s) => s.scenario);
  return useApi<Envelope<RiskData>>(`/electricity/risk?scenario=${encodeURIComponent(scenario)}`);
}
export function useForecast(months?: number) {
  const scenario = useApp((s) => s.scenario);
  const horizon = useApp((s) => s.horizon);
  return useApi<Envelope<ForecastData>>(`/electricity/forecast?scenario=${encodeURIComponent(scenario)}&months=${months ?? horizon}`);
}
