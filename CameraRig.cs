// CameraRig.cs - Phase 7 polish
// Attach to Main Camera. In Play mode:
//   1 / 2 / 3      fly smoothly to the preset views (overview / houses at street level / breach)
//   right mouse    hold and move the mouse to look around
//   W A S D        move,  Q / E  down / up,  Shift  faster,  mouse wheel  forward / back
//   P              print the current view to the Console (to save it as a preset)
//   H              show / hide this help
using UnityEngine;
using UnityEngine.InputSystem;   // Unity 6 projects use the new Input System

public class CameraRig : MonoBehaviour
{
    [System.Serializable]
    public class View { public string name; public Vector3 position; public Vector3 rotation; }

    // Unity coordinates: x = east, z = north (metres from the PLATEAU origin), y = height above sea level (TP)
    public View[] views =
    {
        new View { name = "1 Overview",          position = new Vector3(0f, 900f, -1800f),  rotation = new Vector3(30f, 0f, 0f) },
        new View { name = "2 Houses (street level)",     position = new Vector3(380f, 238f, 20f),   rotation = new Vector3(8f, 30f, 0f) },
        new View { name = "3 Breach area",           position = new Vector3(150f, 330f, -1900f), rotation = new Vector3(25f, 20f, 0f) },
    };
    public float moveSpeed = 60f;          // m/s
    public float lookSpeed = 0.15f;      // degrees per pixel of mouse movement
    public float flyTime = 2.5f;           // seconds for a preset transition

    Vector3 fromPos, toPos; Quaternion fromRot, toRot; float flyT = 1f;
    float yaw, pitch; bool help = true;

    void Start()
    {
        var e = transform.eulerAngles; yaw = e.y; pitch = e.x;
    }

    void Update()
    {
        var kb = Keyboard.current; var mouse = Mouse.current;
        if (kb == null || mouse == null) return;
        Key[] digits = { Key.Digit1, Key.Digit2, Key.Digit3, Key.Digit4, Key.Digit5, Key.Digit6, Key.Digit7, Key.Digit8, Key.Digit9 };
        for (int i = 0; i < views.Length && i < digits.Length; i++)
            if (kb[digits[i]].wasPressedThisFrame) FlyTo(views[i]);
        if (kb.hKey.wasPressedThisFrame) help = !help;
        if (kb.pKey.wasPressedThisFrame)
            Debug.Log($"CameraRig view: position = ({transform.position.x:0.0}, {transform.position.y:0.0}, {transform.position.z:0.0}), " +
                      $"rotation = ({transform.eulerAngles.x:0.0}, {transform.eulerAngles.y:0.0}, 0)");

        if (flyT < 1f)                                          // smooth preset transition
        {
            flyT = Mathf.Min(1f, flyT + Time.deltaTime / flyTime);
            float s = Mathf.SmoothStep(0f, 1f, flyT);
            transform.SetPositionAndRotation(Vector3.Lerp(fromPos, toPos, s), Quaternion.Slerp(fromRot, toRot, s));
            var e = transform.eulerAngles; yaw = e.y; pitch = e.x;
            return;
        }

        if (mouse.rightButton.isPressed)                         // look around
        {
            Vector2 d = mouse.delta.ReadValue();
            yaw += d.x * lookSpeed;
            pitch = (pitch > 180f ? pitch - 360f : pitch) - d.y * lookSpeed;
            pitch = Mathf.Clamp(pitch, -89f, 89f);
            transform.rotation = Quaternion.Euler(pitch, yaw, 0f);
        }
        float speed = moveSpeed * (kb.leftShiftKey.isPressed ? 4f : 1f) * Time.deltaTime;
        Vector3 move = Vector3.zero;
        if (kb.wKey.isPressed) move.z += 1f;
        if (kb.sKey.isPressed) move.z -= 1f;
        if (kb.dKey.isPressed) move.x += 1f;
        if (kb.aKey.isPressed) move.x -= 1f;
        if (kb.eKey.isPressed) move.y += 1f;
        if (kb.qKey.isPressed) move.y -= 1f;
        transform.Translate(move * speed, Space.Self);
        float wheel = mouse.scroll.ReadValue().y / 120f;          // one notch = 1
        transform.Translate(Vector3.forward * wheel * moveSpeed * 0.5f, Space.Self);
    }

    void FlyTo(View v)
    {
        fromPos = transform.position; fromRot = transform.rotation;
        toPos = v.position; toRot = Quaternion.Euler(v.rotation);
        flyT = 0f;
    }

    static readonly string[] EnglishNames = { "1 Overview", "2 Houses (street level)", "3 Breach area" };

    void OnGUI()
    {
        if (!help) return;
        string list = "";
        for (int i = 0; i < views.Length; i++)
        {
            string n = views[i].name;
            bool ascii = true;
            foreach (char ch in n) if (ch > 127) { ascii = false; break; }
            list += (ascii || i >= EnglishNames.Length ? n : EnglishNames[i]) + "\n";
        }
        GUI.Box(new Rect(20, 20, 400, 160),
            "Camera controls (H: show / hide)\n" + list +
            "Right-drag: look around   WASD: move\nQ / E: down / up   Shift: faster\nP: print view to Console   R: rain   L: legend");
    }
}
