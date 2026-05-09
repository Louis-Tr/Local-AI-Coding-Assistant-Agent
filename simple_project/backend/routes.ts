import { add } from "./math.service";

export function getSumRoute(a: number, b: number): number {
  return add(a, b);
}