"""Output format registry. Exporters receive normalized documents, never source names."""
import surge_renderer
import anywhere_renderer

EXPORTERS = {'surge':surge_renderer, 'anywhere':anywhere_renderer}
