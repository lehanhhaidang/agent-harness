import enCanvas from "./locales/en/workflow-canvas.json";
import enExecution from "./locales/en/workflow-execution.json";
import enForms from "./locales/en/workflow-forms.json";
import viCanvas from "./locales/vi/workflow-canvas.json";
import viExecution from "./locales/vi/workflow-execution.json";
import viForms from "./locales/vi/workflow-forms.json";
import enExtras from "./locales/en/workflow-extras.json";
import enEngine from "./locales/en/workflow-engine.json";
import enResources from "./locales/en/workflow-resources.json";
import viExtras from "./locales/vi/workflow-extras.json";
import viEngine from "./locales/vi/workflow-engine.json";
import viResources from "./locales/vi/workflow-resources.json";
import enServices from "./locales/en/workflow-services.json";
import viServices from "./locales/vi/workflow-services.json";
import enCommon from "./locales/en/common.json";
import viCommon from "./locales/vi/common.json";

export const defaultNS = "common";

/** English is the source of truth for keys; every other locale must match it. */
export const resources = {
  en: {
    common: {
      ...enCommon,
      workflows: {
        ...enCommon.workflows,
        ...enExtras.workflows,
        ...enEngine.workflows,
        ...enResources.workflows,
        ...enCanvas.workflows,
        ...enExecution.workflows,
        ...enForms.workflows,
        ...enServices.workflows,
      },
    },
  },
  vi: {
    common: {
      ...viCommon,
      workflows: {
        ...viCommon.workflows,
        ...viExtras.workflows,
        ...viEngine.workflows,
        ...viResources.workflows,
        ...viCanvas.workflows,
        ...viExecution.workflows,
        ...viForms.workflows,
        ...viServices.workflows,
      },
    },
  },
} as const;

export type Language = keyof typeof resources;

export const supportedLanguages = Object.keys(resources) as Language[];

export const fallbackLanguage: Language = "en";
