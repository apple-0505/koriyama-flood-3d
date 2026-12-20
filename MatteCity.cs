// MatteCity.cs - Phase 7 polish
// Makes the imported PLATEAU ground, roads and/or buildings less shiny.
// Works on copies of the materials while playing, so the imported assets are not changed.
// Attach to the FloodWater object (or any object in the scene).
using System.Collections.Generic;
using UnityEngine;

[DefaultExecutionOrder(-100)]   // runs before DamageColorer, so it keeps the matte look for unflooded houses
public class MatteCity : MonoBehaviour
{
    [Tooltip("The imported city model (named 'plateau'). Found automatically if empty.")]
    public Transform cityRoot;
    public bool ground = true;      // terrain (dem)
    public bool roads = true;       // roads (tran)
    public bool buildings = false;  // buildings (bldg)
    [Tooltip("0 = completely matte, 0.5 = Unity's default shine")]
    [Range(0f, 1f)] public float smoothness = 0.1f;
    [Tooltip("Turn off the bright sun highlight and sky reflection on these surfaces")]
    public bool noHighlights = true;

    void Awake()
    {
        Transform root = cityRoot != null ? cityRoot : GameObject.Find("plateau")?.transform;
        if (root == null) { Debug.LogWarning("MatteCity: city model 'plateau' not found"); return; }
        var copies = new Dictionary<Material, Material>();
        int changed = 0;
        foreach (Renderer r in root.GetComponentsInChildren<Renderer>(true))
        {
            string path = GroupName(r.transform, root);
            bool use = (ground && path.Contains("_dem_")) || (roads && path.Contains("_tran_")) ||
                       (buildings && path.Contains("_bldg_"));
            if (!use) continue;
            Material[] mats = r.sharedMaterials;
            for (int i = 0; i < mats.Length; i++)
            {
                if (mats[i] == null) continue;
                if (!copies.TryGetValue(mats[i], out Material m))
                {
                    m = new Material(mats[i]) { name = mats[i].name + " (matte)" };
                    if (m.HasProperty("_Smoothness")) m.SetFloat("_Smoothness", smoothness);
                    if (m.HasProperty("_Glossiness")) m.SetFloat("_Glossiness", smoothness);
                    if (m.HasProperty("_Metallic")) m.SetFloat("_Metallic", 0f);
                    if (noHighlights)
                    {
                        if (m.HasProperty("_SpecularHighlights")) m.SetFloat("_SpecularHighlights", 0f);
                        if (m.HasProperty("_EnvironmentReflections")) m.SetFloat("_EnvironmentReflections", 0f);
                        m.EnableKeyword("_SPECULARHIGHLIGHTS_OFF");
                        m.EnableKeyword("_ENVIRONMENTREFLECTIONS_OFF");
                    }
                    copies[mats[i]] = m;
                }
                mats[i] = m;
            }
            r.sharedMaterials = mats;
            changed++;
        }
        Debug.Log($"MatteCity: {changed} objects made matte ({copies.Count} materials)");
    }

    // Name of the file-level group the object belongs to, e.g. "56400352_bldg_6697_op.gml"
    static string GroupName(Transform t, Transform root)
    {
        string names = "";
        for (Transform p = t; p != null && p != root; p = p.parent) names += p.name + "/";
        return names;
    }
}
