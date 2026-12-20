// RainEffect.cs - Phase 7 polish
// Attach to Main Camera. Creates falling rain streaks around the camera when Play starts.
// Press R in Play mode to switch the rain on / off.
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.Rendering;

public class RainEffect : MonoBehaviour
{
    [Tooltip("Raindrops per second (0 = no rain, 8000 = heavy typhoon rain)")]
    [Range(0, 20000)] public int intensity = 8000;
    [Tooltip("Falling speed (m/s)")]
    public float fallSpeed = 35f;
    [Tooltip("Sideways wind (m/s): x = east, z = north")]
    public Vector2 wind = new Vector2(4f, 1.5f);
    [Tooltip("Size of the rain area around the camera (m)")]
    public float areaSize = 70f;
    [Tooltip("Streak colour (alpha = how visible)")]
    public Color rainColor = new Color32(200, 210, 222, 90);
    [Tooltip("Streak thickness (m)")]
    public float dropWidth = 0.04f;

    ParticleSystem ps;
    bool on = true;

    void Start()
    {
        var go = new GameObject("Rain");
        go.transform.SetParent(transform, false);
        go.transform.localPosition = new Vector3(0f, 20f, 15f);   // above and slightly ahead of the camera

        ps = go.AddComponent<ParticleSystem>();
        ps.Stop(true, ParticleSystemStopBehavior.StopEmittingAndClear);

        var main = ps.main;
        main.loop = true;
        main.startLifetime = 1.4f;
        main.startSpeed = 0f;                                     // movement comes from velocity below
        main.startSize = dropWidth;
        main.startColor = rainColor;
        main.maxParticles = 30000;
        main.simulationSpace = ParticleSystemSimulationSpace.World;
        main.gravityModifier = 0f;

        var shape = ps.shape;
        shape.shapeType = ParticleSystemShapeType.Box;
        shape.scale = new Vector3(areaSize, 1f, areaSize);

        var vel = ps.velocityOverLifetime;
        vel.enabled = true;
        vel.space = ParticleSystemSimulationSpace.World;
        vel.x = new ParticleSystem.MinMaxCurve(wind.x);
        vel.y = new ParticleSystem.MinMaxCurve(-fallSpeed);
        vel.z = new ParticleSystem.MinMaxCurve(wind.y);

        var r = go.GetComponent<ParticleSystemRenderer>();
        r.renderMode = ParticleSystemRenderMode.Stretch;          // long thin streaks along the falling direction
        r.velocityScale = 0.025f;
        r.lengthScale = 1f;
        r.shadowCastingMode = ShadowCastingMode.Off;
        r.receiveShadows = false;
        r.material = MakeRainMaterial();

        ApplyIntensity();
        ps.Play();
    }

    Material MakeRainMaterial()
    {
        var mat = new Material(Shader.Find("Universal Render Pipeline/Particles/Unlit")) { name = "RainStreaks" };
        mat.SetFloat("_Surface", 1f);                             // transparent
        mat.SetFloat("_Blend", 0f);                               // alpha blending
        mat.SetOverrideTag("RenderType", "Transparent");
        mat.SetInt("_SrcBlend", (int)BlendMode.SrcAlpha);
        mat.SetInt("_DstBlend", (int)BlendMode.OneMinusSrcAlpha);
        mat.SetInt("_ZWrite", 0);
        mat.EnableKeyword("_SURFACE_TYPE_TRANSPARENT");
        mat.renderQueue = (int)RenderQueue.Transparent;
        mat.SetColor("_BaseColor", Color.white);                  // colour comes from rainColor
        return mat;
    }

    void ApplyIntensity()
    {
        var em = ps.emission;
        em.rateOverTime = on ? intensity : 0;
    }

    void Update()
    {
        if (ps == null) return;
        var kb = Keyboard.current;
        if (kb != null && kb.rKey.wasPressedThisFrame) on = !on;
        ApplyIntensity();                                         // follows the Intensity slider while playing
        var main = ps.main;
        main.startColor = rainColor;
    }
}
