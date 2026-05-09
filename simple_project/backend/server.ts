import { getSumRoute } from "./routes";

export function startServer(): void {
  const result = getSumRoute(1, 2);
  console.log("sum:", result);
}

startServer();