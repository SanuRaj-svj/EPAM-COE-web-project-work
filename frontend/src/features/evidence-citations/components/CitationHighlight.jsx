export default function CitationHighlight({ regions = [], visible = true }) {
  if (!visible || !Array.isArray(regions) || regions.length === 0) {
    return null
  }

  return (
    <svg
      className="ec-highlight-svg"
      viewBox="0 0 1 1"
      preserveAspectRatio="none"
      aria-label="Citation source highlight overlay"
    >
      {regions.map((region) => {
        const hasPolygon = Array.isArray(region.polygon) && region.polygon.length >= 3
        if (hasPolygon) {
          const pointsStr = region.polygon.map((pt) => `${pt[0]},${pt[1]}`).join(' ')
          return (
            <polygon
              key={region.evidence_id}
              points={pointsStr}
              className="ec-highlight-shape"
              data-evidence-id={region.evidence_id}
              data-block-id={region.block_id ?? ''}
            />
          )
        }

        const hasRect =
          Number.isFinite(region.x) &&
          Number.isFinite(region.y) &&
          Number.isFinite(region.width) &&
          Number.isFinite(region.height) &&
          region.width > 0 &&
          region.height > 0

        if (hasRect) {
          return (
            <rect
              key={region.evidence_id}
              x={region.x}
              y={region.y}
              width={region.width}
              height={region.height}
              className="ec-highlight-shape"
              data-evidence-id={region.evidence_id}
              data-block-id={region.block_id ?? ''}
            />
          )
        }

        return null
      })}
    </svg>
  )
}
