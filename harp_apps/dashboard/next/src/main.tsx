import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router";
import { createQueryClient } from "./api/createQueryClient";
import { SmokePage } from "./pages/SmokePage";
import "./index.css";

const queryClient = createQueryClient();
// Without its last slash, for `/next` to be the home page as well as `/next/`.
const basename = import.meta.env.BASE_URL.replace(/\/$/, "");
const router = createBrowserRouter([{ path: "/", element: <SmokePage /> }], { basename });
const root = document.getElementById("root");

if (root) {
  createRoot(root).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </StrictMode>,
  );
}
