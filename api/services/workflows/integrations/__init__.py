"""What each service step does, by operation (spec W11-01)."""

from collections.abc import Mapping

from enums.workflows import NodeType
from services.workflows.integrations.base import Integration
from services.workflows.integrations.coingecko import COINGECKO
from services.workflows.integrations.gmail import GMAIL
from services.workflows.integrations.google_sheets import GOOGLE_SHEETS
from services.workflows.integrations.notion import NOTION
from services.workflows.integrations.quickchart import QUICKCHART
from services.workflows.integrations.x import X

INTEGRATIONS: Mapping[NodeType, Integration] = {
    NodeType.COINGECKO: COINGECKO,
    NodeType.QUICKCHART: QUICKCHART,
    NodeType.NOTION: NOTION,
    NodeType.X: X,
    NodeType.GOOGLE_SHEETS: GOOGLE_SHEETS,
    NodeType.GMAIL: GMAIL,
}
