// A short list of common cars, only to save typing. It is a convenience, not a source of truth: it fills in the vehicle type and the fuel choices,
// and the person can change both. A car that is not listed is added with the "Not listed" choice. The served models do not read the make or the model;
// they read the vehicle type (class) and the driving signals, so a wrong or missing entry here cannot change an estimate, only the starting choices.
import type { FuelType, VehicleClass } from "../api/types";

export type Body = "car" | "suv";                         // car: hatchback, saloon, estate. suv: SUV, MPV, van, pickup (the "larger vehicle" class)
interface Model { name: string; body: Body; fuels: FuelType[] }

export const CATALOGUE: Record<string, Model[]> = {
  "Maruti Suzuki": [
    { name: "Alto K10", body: "car", fuels: ["petrol"] }, { name: "Swift", body: "car", fuels: ["petrol"] },
    { name: "Baleno", body: "car", fuels: ["petrol"] }, { name: "Dzire", body: "car", fuels: ["petrol"] },
    { name: "Brezza", body: "suv", fuels: ["petrol"] }, { name: "Ertiga", body: "suv", fuels: ["petrol"] },
    { name: "Grand Vitara", body: "suv", fuels: ["petrol", "hybrid"] },
  ],
  Hyundai: [
    { name: "Grand i10 Nios", body: "car", fuels: ["petrol"] }, { name: "i20", body: "car", fuels: ["petrol", "diesel"] },
    { name: "Verna", body: "car", fuels: ["petrol", "diesel"] }, { name: "Venue", body: "suv", fuels: ["petrol", "diesel"] },
    { name: "Creta", body: "suv", fuels: ["petrol", "diesel"] },
  ],
  Tata: [
    { name: "Tiago", body: "car", fuels: ["petrol"] }, { name: "Altroz", body: "car", fuels: ["petrol", "diesel"] },
    { name: "Punch", body: "suv", fuels: ["petrol"] }, { name: "Nexon", body: "suv", fuels: ["petrol", "diesel"] },
    { name: "Harrier", body: "suv", fuels: ["diesel"] },
  ],
  Mahindra: [
    { name: "Bolero", body: "suv", fuels: ["diesel"] }, { name: "Thar", body: "suv", fuels: ["petrol", "diesel"] },
    { name: "Scorpio-N", body: "suv", fuels: ["petrol", "diesel"] }, { name: "XUV700", body: "suv", fuels: ["petrol", "diesel"] },
  ],
  Honda: [
    { name: "Amaze", body: "car", fuels: ["petrol"] }, { name: "City", body: "car", fuels: ["petrol", "hybrid"] },
    { name: "Civic", body: "car", fuels: ["petrol", "diesel"] }, { name: "Elevate", body: "suv", fuels: ["petrol"] },
  ],
  Toyota: [
    { name: "Glanza", body: "car", fuels: ["petrol"] }, { name: "Corolla", body: "car", fuels: ["petrol", "hybrid"] },
    { name: "Camry", body: "car", fuels: ["hybrid"] }, { name: "Prius", body: "car", fuels: ["hybrid"] },
    { name: "Urban Cruiser Hyryder", body: "suv", fuels: ["petrol", "hybrid"] }, { name: "Innova", body: "suv", fuels: ["petrol", "diesel", "hybrid"] },
    { name: "Fortuner", body: "suv", fuels: ["petrol", "diesel"] },
  ],
  Kia: [
    { name: "Sonet", body: "suv", fuels: ["petrol", "diesel"] }, { name: "Seltos", body: "suv", fuels: ["petrol", "diesel"] },
    { name: "Carens", body: "suv", fuels: ["petrol", "diesel"] },
  ],
  Renault: [
    { name: "Kwid", body: "car", fuels: ["petrol"] }, { name: "Kiger", body: "suv", fuels: ["petrol"] }, { name: "Triber", body: "suv", fuels: ["petrol"] },
  ],
  Volkswagen: [
    { name: "Polo", body: "car", fuels: ["petrol", "diesel"] }, { name: "Virtus", body: "car", fuels: ["petrol"] }, { name: "Taigun", body: "suv", fuels: ["petrol"] },
  ],
  Skoda: [
    { name: "Slavia", body: "car", fuels: ["petrol"] }, { name: "Octavia", body: "car", fuels: ["petrol", "diesel"] }, { name: "Kushaq", body: "suv", fuels: ["petrol"] },
  ],
  Ford: [
    { name: "Figo", body: "car", fuels: ["petrol", "diesel"] }, { name: "Fiesta", body: "car", fuels: ["petrol", "diesel"] },
    { name: "EcoSport", body: "suv", fuels: ["petrol", "diesel"] }, { name: "Endeavour", body: "suv", fuels: ["diesel"] },
  ],
};

export const MAKES = Object.keys(CATALOGUE).sort((a, b) => a.localeCompare(b));
export const NOT_LISTED = "__other__";

/** The vehicle class the app uses, from the body and the fuel. The trained classes are: ordinary car, hybrid car, larger vehicle.
 *  A hybrid is always the hybrid class (the app has no hybrid SUV class), and a hybrid is "hybrid" fuel, not petrol. */
export function classFor(body: Body, fuel: FuelType): VehicleClass {
  if (fuel === "hybrid") return "Class I - HEV";
  return body === "suv" ? "Class II" : "Class I - ICEV";
}

export const FUEL_LABEL: Record<FuelType, string> = { petrol: "Petrol", diesel: "Diesel", hybrid: "Hybrid (petrol engine plus battery)", other: "Other (CNG, LPG, electric range-extender)" };

/** Model years offered: next year back to 1990, the same range the server accepts. */
export function modelYears(now = new Date().getFullYear()): number[] {
  const top = Math.min(now + 1, 2030);
  return Array.from({ length: top - 1990 + 1 }, (_, i) => top - i);
}
