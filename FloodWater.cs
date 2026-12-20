// FloodWater.cs - Phase 7, step 7.4
// Builds a water surface from the iRIC simulation (exported by export_unity_water.py into
// Assets/StreamingAssets/Flood) and animates it. Attach to an empty GameObject at (0, 0, 0).
using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;
using UnityEngine.Rendering;

public class FloodWater : MonoBehaviour
{
    [Tooltip("Water material: URP Lit, Surface Type = Transparent")]
    public Material waterMaterial;
    [Tooltip("Simulated seconds per real second (600 = 10 minutes of flood per second)")]
    public float playbackSpeed = 600f;
    [Tooltip("Water shallower than this is hidden (m)")]
    public float minDepth = 0.05f;
    [Tooltip("Size of one wave-texture tile on the ground (m)")]
    public float uvTileMeters = 25f;
    public bool playOnStart = true;

    // Seconds since the breach - read by DamageColorer
    public static float CurrentTime { get; private set; }

    [Serializable]
    class Meta { public int nx, ny, nt; public float cell, x0, z0; public float[] times; public string run; }

    Meta meta;
    float[] ground, depth;
    Mesh mesh;
    Vector3[] verts;
    bool[] wetVert;
    int[] cellCorner;                 // north-west corner vertex of every cell that may hold water
    readonly List<int> tris = new List<int>();
    float t, lastT = -1f;
    bool playing;
    static readonly DateTime Start0 = new DateTime(2019, 10, 13, 0, 0, 0);   // nominal start (JST)

    void Start()
    {
        string dir = Path.Combine(Application.streamingAssetsPath, "Flood");
        meta = JsonUtility.FromJson<Meta>(File.ReadAllText(Path.Combine(dir, "water_meta.json")));
        ground = ReadFloats(Path.Combine(dir, "ground.bin"), meta.nx * meta.ny);
        depth = ReadFloats(Path.Combine(dir, "depth.bin"), meta.nx * meta.ny * meta.nt);
        BuildMesh();
        playing = playOnStart;
        UpdateWater(true);
        Debug.Log($"FloodWater: run {meta.run}, {meta.nx} x {meta.ny} cells, {meta.nt} time steps");
    }

    static float[] ReadFloats(string path, int count)
    {
        byte[] bytes = File.ReadAllBytes(path);
        var arr = new float[count];
        Buffer.BlockCopy(bytes, 0, arr, 0, Math.Min(bytes.Length, count * 4));
        return arr;
    }

    void BuildMesh()
    {
        int nx = meta.nx, ny = meta.ny;
        verts = new Vector3[nx * ny];
        for (int r = 0; r < ny; r++)
            for (int c = 0; c < nx; c++)
            {
                int i = r * nx + c;
                float g = float.IsNaN(ground[i]) ? 0f : ground[i];
                verts[i] = new Vector3(meta.x0 + c * meta.cell, g - 1f, meta.z0 - r * meta.cell);
            }
        var cells = new List<int>();
        for (int r = 0; r < ny - 1; r++)
            for (int c = 0; c < nx - 1; c++)
            {
                int a = r * nx + c, b = a + 1, d = a + nx, e = d + 1;
                if (float.IsNaN(ground[a]) || float.IsNaN(ground[b]) || float.IsNaN(ground[d]) || float.IsNaN(ground[e]))
                    continue;
                cells.Add(a);
            }
        cellCorner = cells.ToArray();
        wetVert = new bool[verts.Length];
        var uvs = new Vector2[verts.Length];               // world-based texture coordinates for waves
        for (int i = 0; i < verts.Length; i++)
            uvs[i] = new Vector2(verts[i].x / uvTileMeters, verts[i].z / uvTileMeters);
        mesh = new Mesh { indexFormat = IndexFormat.UInt32, name = "FloodWaterMesh" };
        mesh.MarkDynamic();
        mesh.vertices = verts;
        mesh.uv = uvs;
        mesh.SetTriangles(tris, 0);
        mesh.RecalculateBounds();
        gameObject.AddComponent<MeshFilter>().sharedMesh = mesh;
        var mr = gameObject.AddComponent<MeshRenderer>();
        mr.sharedMaterial = waterMaterial;
        mr.shadowCastingMode = ShadowCastingMode.Off;
    }

    void Update()
    {
        if (meta == null) return;
        float end = meta.times[meta.nt - 1];
        if (playing)
        {
            t += Time.deltaTime * playbackSpeed;
            if (t >= end) { t = end; playing = false; }
        }
        UpdateWater(false);
    }

    void UpdateWater(bool force)
    {
        if (!force && Mathf.Approximately(t, lastT)) return;
        lastT = t;
        CurrentTime = t;
        float step = meta.nt > 1 ? meta.times[1] - meta.times[0] : 600f;
        float f = Mathf.Clamp((t - meta.times[0]) / step, 0f, meta.nt - 1);
        int k0 = Mathf.FloorToInt(f), k1 = Mathf.Min(k0 + 1, meta.nt - 1);
        float w = f - k0;
        int n = meta.nx * meta.ny, o0 = k0 * n, o1 = k1 * n;
        for (int i = 0; i < n; i++)
        {
            float g = ground[i];
            if (float.IsNaN(g)) continue;
            float d = depth[o0 + i] * (1f - w) + depth[o1 + i] * w;
            wetVert[i] = d > minDepth;
            verts[i].y = wetVert[i] ? g + d : g;
        }
        // draw only cells whose four corners are all wet, so no water shows on dry ground
        int nx = meta.nx;
        tris.Clear();
        foreach (int a in cellCorner)
        {
            int b = a + 1, dd = a + nx, e = dd + 1;
            if (!(wetVert[a] && wetVert[b] && wetVert[dd] && wetVert[e])) continue;
            tris.Add(a); tris.Add(b); tris.Add(dd);   // clockwise seen from above = faces up
            tris.Add(b); tris.Add(e); tris.Add(dd);
        }
        mesh.vertices = verts;
        mesh.SetTriangles(tris, 0, false);
        mesh.RecalculateNormals();
        mesh.RecalculateBounds();
    }

    void OnGUI()
    {
        if (meta == null) return;
        float end = meta.times[meta.nt - 1];
        GUILayout.BeginArea(new Rect(20, Screen.height - 80, 760, 64), GUI.skin.box);
        GUILayout.BeginHorizontal();
        if (GUILayout.Button(playing ? "Pause" : "Play", GUILayout.Width(90)))
        {
            if (!playing && t >= end) t = 0f;
            playing = !playing;
        }
        GUILayout.Label($"Oct {Start0.AddSeconds(t):dd, HH:mm}   {t / 3600f:0.0} h after the levee breach   (nominal clock, preliminary run)");
        GUILayout.EndHorizontal();
        float nt = GUILayout.HorizontalSlider(t, 0f, end);
        if (!Mathf.Approximately(nt, t)) { t = nt; playing = false; }
        GUILayout.EndArea();
    }
}
