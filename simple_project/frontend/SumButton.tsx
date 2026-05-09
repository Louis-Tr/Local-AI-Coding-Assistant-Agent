import { fetchSum } from "./api";

// @ts-ignore
export async function SumButton(): Promise<void> {
  const result = await fetchSum(1, 2);
  console.log(result);
}