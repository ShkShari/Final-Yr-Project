# Flood Intelligence — Mumbai (Frontend)

React + TypeScript (Vite) frontend for the final year project **Machine Learning Approaches for Urban Flood and Waterlogging Prediction in Mumbai**.

## Pages

- `/` — Landing page: problem statement hero, goal and vision, method, results, data plan, scope and limits.
- `/dashboard` — Interactive dashboard: overview, flood map, prediction rule, route waterlogging check, rainfall analytics, historical events, model comparison, reports and sources.

## Run

```bash
npm install
npm run dev
```

Open http://127.0.0.1:5173

## Build

```bash
npm run build
npm run preview
```

## Structure

```
.agents/skills/      Agent skills copied from the main project
src/
  data/project.ts    Project facts, datasets, results and sample series
  components/        Icons, line chart, map view (Leaflet), rain canvas
  pages/Landing.tsx  First page
  pages/Dashboard.tsx Second page (dashboard)
  styles.css         Direction: Industrial dark instrument
```

## Notes

- Map tiles: Esri World Imagery. Location search: Nominatim. Routing: OSRM demo server. These need internet access.
- Charts are labelled sample series. Replace them with processed rainfall data before reporting.
- The prediction page uses the validated simple rule (3-hour rainfall ≥ 27 mm). It does not run the trained model.
