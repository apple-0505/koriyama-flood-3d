# 3D reproduction of the 2019 Koriyama flood

Code for the graduation thesis "3D City Modeling for Disaster Resilience"
(May Eichhorn, Akita International University, 2027).

## Python scripts (in order of use)
1. extract_attributes.py – structure type and flood risk from PLATEAU CityGML (Section 3.3)
2. convert_dem.py – converts GSI elevation data
3. gsi_depth_tiles.py / gsi_damage.py – damage estimate from GSI's flood-depth map (Section 4.3)
4. make_iric_input.py – iRIC terrain with feeder channels and breach gaps (Section 4.4)
5. analyze_iric.py – reads the iRIC results
6. damage_from_sim.py – damage over time (Section 4.5)
7. make_czml.py / make_damage_czml.py – CZML files for Re:Earth
8. export_unity_water.py – data for Unity
9. spot_check.py – spot check of extracted attributes

## Unity scripts
C# scripts for Unity 6000.3.10f1 with the PLATEAU SDK (Section 5.3).

## Data
The data are not included. They can be downloaded from
PLATEAU (G-Spatial Information Center) and GSI (Fundamental Geospatial Data).
