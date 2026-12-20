// WaterLook.cs - Phase 7 polish
// Makes the flood water look like water: generates a soft wave normal map at start
// (no texture file needed) and slowly moves it, so the surface ripples and reflects light.
// Attach to the FloodWater object (next to FloodWater).
using System.Collections;
using UnityEngine;

[RequireComponent(typeof(FloodWater))]
public class WaterLook : MonoBehaviour
{
    [Tooltip("How strong the ripples look (0 = flat, 1 = strong)")]
    [Range(0f, 2f)] public float waveStrength = 0.6f;
    [Tooltip("How fast the ripples drift")]
    public Vector2 waveSpeed = new Vector2(0.02f, 0.012f);
    [Tooltip("Water colour (alpha = transparency)")]
    public Color waterColor = new Color32(52, 104, 150, 170);
    [Tooltip("How shiny / mirror-like the water is (0 = matte, 1 = mirror)")]
    [Range(0f, 1f)] public float smoothness = 0.7f;

    Material mat;
    Vector2 offset;

    IEnumerator Start()
    {
        yield return null;                                   // wait one frame: FloodWater creates the mesh renderer in its Start
        var mr = GetComponent<MeshRenderer>();
        if (mr == null || mr.sharedMaterial == null) { Debug.LogWarning("WaterLook: no water material yet"); yield break; }
        mat = mr.material;                                   // instance, so the asset stays unchanged
        mat.SetColor("_BaseColor", waterColor);
        mat.SetTexture("_BumpMap", MakeWaveNormalMap(256));
        mat.SetFloat("_BumpScale", waveStrength);
        mat.EnableKeyword("_NORMALMAP");
        mat.SetFloat("_Smoothness", smoothness);
        mat.SetFloat("_Metallic", 0f);
    }

    void Update()
    {
        if (mat == null) return;
        offset += waveSpeed * Time.deltaTime;
        mat.SetTextureOffset("_BaseMap", offset);           // URP Lit uses the base map tiling for the normal map
        mat.SetFloat("_BumpScale", waveStrength);
        mat.SetFloat("_Smoothness", smoothness);
        mat.SetColor("_BaseColor", waterColor);
    }

    // Tileable wave pattern: a few overlapping sine waves in different directions -> height -> normals
    static Texture2D MakeWaveNormalMap(int size)
    {
        var h = new float[size, size];
        int[,] dirs = { { 1, 0 }, { 0, 1 }, { 1, 1 }, { 2, -1 }, { -1, 3 }, { 3, 2 } };
        float[] amp = { 1f, 0.8f, 0.6f, 0.45f, 0.35f, 0.25f };
        for (int y = 0; y < size; y++)
            for (int x = 0; x < size; x++)
            {
                float v = 0f;
                for (int k = 0; k < amp.Length; k++)
                {
                    float phase = 2f * Mathf.PI * (dirs[k, 0] * x + dirs[k, 1] * y) / size * (k + 1);
                    v += amp[k] * Mathf.Sin(phase + k * 1.7f);
                }
                h[x, y] = v;
            }
        var tex = new Texture2D(size, size, TextureFormat.RGBA32, true, true) { wrapMode = TextureWrapMode.Repeat };
        var px = new Color[size * size];
        for (int y = 0; y < size; y++)
            for (int x = 0; x < size; x++)
            {
                float dx = h[(x + 1) % size, y] - h[(x - 1 + size) % size, y];
                float dy = h[x, (y + 1) % size] - h[x, (y - 1 + size) % size];
                Vector3 n = new Vector3(-dx * 0.25f, -dy * 0.25f, 1f).normalized;
                px[y * size + x] = new Color(n.x * 0.5f + 0.5f, n.y * 0.5f + 0.5f, n.z * 0.5f + 0.5f, 1f);
            }
        tex.SetPixels(px);
        tex.Apply(true);
        return tex;
    }
}
