// DamageColorer.cs - Phase 7, step 7.5
// Colours the imported PLATEAU houses by damage class, following the flood time of FloodWater.
// Reads Assets/StreamingAssets/Flood/damage_timeline.csv (columns: id, time_s, damage).
// Houses are found by name: the PLATEAU SDK names each building object by its ID (bldg_...).
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using UnityEngine;

public class DamageColorer : MonoBehaviour
{
    [Tooltip("The imported city model (the object named 'plateau'). Found automatically if empty.")]
    public Transform cityRoot;

    static readonly Dictionary<string, Color> Colors = new Dictionary<string, Color>
    {
        { "一部損壊", new Color32(242, 209, 78, 255) },
        { "半壊", new Color32(242, 154, 58, 255) },
        { "大規模半壊", new Color32(224, 72, 47, 255) },
        { "全壊", new Color32(142, 27, 43, 255) },
    };

    class House
    {
        public readonly List<Renderer> renderers = new List<Renderer>();
        public readonly List<Material[]> original = new List<Material[]>();
        public readonly List<float> times = new List<float>();
        public readonly List<string> classes = new List<string>();
        public int shown = -2;
    }

    // Read by DamageLegend: number of houses in each class at the current time
    public static readonly string[] ClassOrder = { "一部損壊", "半壊", "大規模半壊", "全壊" };
    public static readonly Dictionary<string, Color> ClassColors = Colors;
    public static readonly int[] Counts = new int[4];
    public static int HouseTotal;

    readonly List<House> houses = new List<House>();
    readonly Dictionary<string, Material> materials = new Dictionary<string, Material>();

    void Start()
    {
        var shader = Shader.Find("Universal Render Pipeline/Lit");
        foreach (var kv in Colors)
        {
            var m = new Material(shader) { name = "Damage_" + kv.Key };
            m.SetColor("_BaseColor", kv.Value);
            m.SetFloat("_Smoothness", 0.15f);
            materials[kv.Key] = m;
        }

        var byId = new Dictionary<string, House>();
        string path = Path.Combine(Application.streamingAssetsPath, "Flood", "damage_timeline.csv");
        foreach (string raw in File.ReadAllLines(path, Encoding.UTF8))
        {
            string[] p = raw.Trim().TrimStart('\uFEFF').Split(',');
            if (p.Length < 3 || p[0] == "id") continue;
            if (!byId.TryGetValue(p[0], out House h)) { h = new House(); byId[p[0]] = h; }
            h.times.Add(float.Parse(p[1], CultureInfo.InvariantCulture));
            h.classes.Add(p[2]);
        }

        Transform root = cityRoot != null ? cityRoot : GameObject.Find("plateau")?.transform;
        if (root == null) { Debug.LogError("DamageColorer: city model 'plateau' not found"); return; }
        int objects = 0;
        foreach (Transform tr in root.GetComponentsInChildren<Transform>(true))
        {
            if (!byId.TryGetValue(tr.name, out House h)) continue;
            foreach (Renderer r in tr.GetComponentsInChildren<Renderer>(true))
            {
                h.renderers.Add(r);
                h.original.Add(r.sharedMaterials);
            }
            objects++;
        }
        foreach (House h in byId.Values)
            if (h.renderers.Count > 0) houses.Add(h);
        Debug.Log($"DamageColorer: {byId.Count} houses in the timeline, {houses.Count} found in the city model ({objects} objects)");
    }

    void Update()
    {
        float t = FloodWater.CurrentTime;
        System.Array.Clear(Counts, 0, Counts.Length);
        HouseTotal = houses.Count;
        foreach (House h in houses)
        {
            int k = -1;
            for (int i = 0; i < h.times.Count && h.times[i] <= t; i++) k = i;
            string cls = k >= 0 ? h.classes[k] : null;
            int ci = cls == null ? -1 : System.Array.IndexOf(ClassOrder, cls);
            if (ci >= 0) Counts[ci]++;
            if (k == h.shown) continue;
            h.shown = k;
            for (int i = 0; i < h.renderers.Count; i++)
            {
                if (cls == null || !materials.TryGetValue(cls, out Material m))
                {
                    h.renderers[i].sharedMaterials = h.original[i];   // not flooded yet: original look
                    continue;
                }
                var arr = new Material[h.original[i].Length];
                for (int j = 0; j < arr.Length; j++) arr[j] = m;
                h.renderers[i].sharedMaterials = arr;
            }
        }
    }
}
