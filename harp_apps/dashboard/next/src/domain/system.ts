export const systemKeys = {
  all: ["system"] as const,
  info: () => [...systemKeys.all, "info"] as const,
  proxy: () => [...systemKeys.all, "proxy"] as const,
  settings: () => [...systemKeys.all, "settings"] as const,
  dependencies: () => [...systemKeys.all, "dependencies"] as const,
  storage: () => [...systemKeys.all, "storage"] as const,
};
