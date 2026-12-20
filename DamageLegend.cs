// DamageLegend.cs - Phase 7 polish
// Shows a legend of the damage colours with the number of houses in each class at the
// current flood time. Attach to the FloodWater object (next to DamageColorer).
// Press L in Play mode to show / hide it.
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.InputSystem;

public class DamageLegend : MonoBehaviour
{
    public bool show = true;
    [Tooltip("Text size of the legend")]
    public int fontSize = 16;

    readonly Dictionary<string, Texture2D> swatches = new Dictionary<string, Texture2D>();
    // English names of the Cabinet Office damage classes
    static readonly Dictionary<string, string> English = new Dictionary<string, string>
    {
        { "全壊", "Completely destroyed" },
        { "大規模半壊", "Major half-destroyed" },
        { "半壊", "Half-destroyed" },
        { "一部損壊", "Partially damaged" },
    };
    GUIStyle label, title, note, box;

    void Update()
    {
        var kb = Keyboard.current;
        if (kb != null && kb.lKey.wasPressedThisFrame) show = !show;
    }

    void OnGUI()
    {
        if (!show) return;
        if (label == null)
        {
            box = new GUIStyle(GUI.skin.box);
            box.normal.background = Solid(new Color(0.06f, 0.09f, 0.12f, 0.78f));
            box.padding = new RectOffset(14, 14, 10, 12);
            title = new GUIStyle(GUI.skin.label) { fontSize = fontSize + 1, fontStyle = FontStyle.Bold, wordWrap = true };
            title.normal.textColor = new Color(0.93f, 0.95f, 0.97f);
            label = new GUIStyle(GUI.skin.label) { fontSize = fontSize };
            label.normal.textColor = new Color(0.93f, 0.95f, 0.97f);
            note = new GUIStyle(GUI.skin.label) { fontSize = fontSize - 4, wordWrap = true };
            note.normal.textColor = new Color(0.75f, 0.78f, 0.82f);
            foreach (var kv in DamageColorer.ClassColors) swatches[kv.Key] = Solid(kv.Value);
        }

        float w = 360f, sw = fontSize + 4f;
        // the background box grows with its content, so nothing gets cut off
        GUILayout.BeginArea(new Rect(Screen.width - w - 20f, 20f, w, Screen.height - 40f));
        GUILayout.BeginVertical(box);
        GUILayout.Label("House damage (estimated, 2019 criteria)", title);
        GUILayout.Space(6f);
        int damaged = 0;
        for (int i = DamageColorer.ClassOrder.Length - 1; i >= 0; i--)   // worst class first
        {
            string c = DamageColorer.ClassOrder[i];
            int n = DamageColorer.Counts[i];
            damaged += n;
            GUILayout.BeginHorizontal();
            Rect r = GUILayoutUtility.GetRect(sw, sw, GUILayout.Width(sw), GUILayout.Height(sw));
            r.y += 4f;
            GUI.DrawTexture(r, swatches[c]);                           // colour square
            GUILayout.Space(10f);
            GUILayout.Label(English[c], label, GUILayout.Width(200f));
            GUILayout.Label($"{n,5}", label);
            GUILayout.EndHorizontal();
        }
        GUILayout.Space(6f);
        GUILayout.Label($"Flooded now: {damaged} of the {DamageColorer.HouseTotal} houses that flood in this simulation. "
                        + "Uncoloured: not flooded yet, or not a house. Small buildings of unknown structure are assumed "
                        + "to be wooden houses.", note);
        GUILayout.EndVertical();
        GUILayout.EndArea();
    }

    static Texture2D Solid(Color c)
    {
        var t = new Texture2D(1, 1);
        t.SetPixel(0, 0, c);
        t.Apply();
        return t;
    }
}
