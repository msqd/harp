import { mount } from "./mount";
import { routes } from "./routes";
import "./index.css";

const root = document.getElementById("root");

if (root) {
  mount(root, { routes, loadSentry: () => import("./errors/sentry") });
}
