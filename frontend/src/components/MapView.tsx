import { useEffect, useRef } from 'react'
import L from 'leaflet'

type Hotspot = { name: string; lat: number; lon: number }

export type LayerKey = 'events' | 'risk' | 'wards' | 'elevation' | 'land'

type Props = {
  hotspots: Hotspot[]
  layers?: LayerKey[]
  height?: number
  marker?: { lat: number; lon: number; label: string } | null
  center?: [number, number]
  zoom?: number
}

const RISK_ZONES: [number, number, number][] = [
  [19.01, 72.842, 850],
  [19.073, 72.884, 700],
  [19.103, 72.84, 600],
]

function popup(h: Hotspot) {
  return `<b>${h.name}</b><br><span class="map-pop-alert">Illustrative sample point</span><br>Demonstration marker only. Not a verified current flood report.`
}

export default function MapView({ hotspots, layers = ['events', 'risk'], height = 430, marker = null, center = [19.076, 72.8777], zoom = 11 }: Props) {
  const elRef = useRef<HTMLDivElement>(null)
  const mapRef = useRef<L.Map | null>(null)
  const groupsRef = useRef<Record<LayerKey, L.LayerGroup> | null>(null)
  const markerRef = useRef<L.Marker | null>(null)

  useEffect(() => {
    if (!elRef.current || mapRef.current) return
    const map = L.map(elRef.current, { zoomControl: true }).setView(center, zoom)
    L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
      attribution: 'Tiles &copy; Esri',
      maxZoom: 18,
    }).addTo(map)

    const groups: Record<LayerKey, L.LayerGroup> = {
      events: L.layerGroup(),
      risk: L.layerGroup(),
      wards: L.layerGroup(),
      elevation: L.layerGroup(),
      land: L.layerGroup(),
    }
    hotspots.forEach((h) =>
      L.circleMarker([h.lat, h.lon], { radius: 7, color: '#FF6B5E', weight: 2, fillColor: '#FF6B5E', fillOpacity: 0.85 })
        .bindPopup(popup(h))
        .addTo(groups.events),
    )
    RISK_ZONES.forEach(([lat, lon, radius]) =>
      L.circle([lat, lon], { radius, color: '#F2B84B', weight: 1, fillColor: '#F2B84B', fillOpacity: 0.12 }).addTo(groups.risk),
    )
    L.polyline(
      [
        [18.94, 72.82],
        [18.98, 72.83],
        [19.02, 72.84],
        [19.06, 72.86],
        [19.11, 72.87],
        [19.17, 72.9],
      ],
      { color: '#3FD9E8', weight: 2, dashArray: '5 6', opacity: 0.7 },
    ).addTo(groups.wards)
    L.circle([19.02, 72.84], { radius: 1100, color: '#F2B84B', fillColor: '#F2B84B', fillOpacity: 0.12 }).addTo(groups.elevation)
    L.circle([19.11, 72.87], { radius: 900, color: '#57D69A', fillColor: '#57D69A', fillOpacity: 0.12 }).addTo(groups.land)

    mapRef.current = map
    groupsRef.current = groups
    return () => {
      map.remove()
      mapRef.current = null
      groupsRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    const map = mapRef.current
    const groups = groupsRef.current
    if (!map || !groups) return
    ;(Object.keys(groups) as LayerKey[]).forEach((key) => {
      if (layers.includes(key)) groups[key].addTo(map)
      else map.removeLayer(groups[key])
    })
  }, [layers])

  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    if (markerRef.current) {
      map.removeLayer(markerRef.current)
      markerRef.current = null
    }
    if (marker) {
      markerRef.current = L.marker([marker.lat, marker.lon]).addTo(map).bindPopup(`<b>Searched location</b><br>${marker.label}`).openPopup()
      map.setView([marker.lat, marker.lon], 16, { animate: true })
    }
  }, [marker])

  useEffect(() => {
    const map = mapRef.current
    if (map && !marker) map.setView(center, zoom)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [center[0], center[1], zoom])

  return <div ref={elRef} style={{ height }} className="map" />
}
