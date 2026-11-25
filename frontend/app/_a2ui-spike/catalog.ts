// THROWAWAY SPIKE. The allow list: only these components can be placed by an agent.
import { Catalog } from "@a2ui/web_core";
import {
  A2uiButton,
  A2uiCard,
  A2uiColumn,
  A2uiDivider,
  A2uiList,
  A2uiRow,
  A2uiText,
  basicCatalog,
} from "@a2ui/web_core/catalogs/basic/v1";

export const FOLIO_CATALOG_ID = "https://folio.khamseaffan.com/a2ui/catalogs/spike-v1";

export const ALLOWED_COMPONENTS = ["Text", "Row", "Column", "Card", "List", "Divider", "Button"];

export const folioCatalog = new Catalog(
  FOLIO_CATALOG_ID,
  "1.0",
  [A2uiText, A2uiRow, A2uiColumn, A2uiCard, A2uiList, A2uiDivider, A2uiButton],
  [...basicCatalog.functions.values()].filter((f) => f.name === "formatString"),
);
