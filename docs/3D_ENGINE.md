# Experimental 3D engine

## Scene architecture

The 3D LAB is lazy-loaded from `frontend/src/main.tsx`. `LabView.tsx` owns the optional UI and uses the existing runtime store. It does not open a second WebSocket. `LabScene.tsx` creates the React Three Fiber canvas, renderer, lights, camera controls and scene elements. Three.js supplies geometry and materials, and Drei supplies orbit controls. The 2D dashboard remains available if WebGL initialization fails.

## Geometry and resources

`labGeometry.ts` builds procedural, batched architecture for five workstations and the central Collective Intelligence Hub. `labLayout.ts` defines station locations. Graphite surfaces, cyan strips and runtime agent accents distinguish the rooms. Geometry and material resources are disposed when the scene unmounts. The optional character batch uses shared geometry and materials with individual silhouettes from `agentCharacters.ts`.

`LivingAgents.tsx` and `livingRig.ts` project lifecycle state onto waypoint movement and poses. This is visual interpolation of runtime state, not an independent agent scheduler. Workstation activity and communication overlays use actual state and messages. Characters, living movement, hub and communication overlays are optional.

## Camera and quality

`cinema.ts` defines overview, command, portrait, workstation, hub and showcase shots. Camera transitions can be interrupted by manual controls. Room focus, agent selection and following use the same scene state. Presentation mode offers fullscreen when available and a fallback surface with an exit control.

LOW is the default with a 0.7 pixel ratio. BALANCED uses 1.0 and CINEMATIC uses 1.35 with additional detail. The presets avoid mandatory postprocessing. Demand rendering and bounded invalidation reduce work when the view is stationary. Reduced-motion preferences limit animation.

## Replay and synchronization

`replay.ts` fetches persisted mission events through read-only REST endpoints. It sorts and deduplicates by sequence and reconstructs only recorded states and messages. Missing states remain UNKNOWN. Playback, scrubbing and speed controls operate on separate replay state. Returning to live mode restores the runtime store. Replay does not submit tasks or invoke providers.

## Limitations

Formal M06 sustained performance acceptance remains NO-GO. Short preview samples do not certify Intel UHD 620 performance. WebGL support depends on the browser and driver. The lazy scene bundle is large, and the rendering fallback does not provide 3D functionality. See the [release status](RELEASE_STATUS.md) and [release status](RELEASE_STATUS.md).
