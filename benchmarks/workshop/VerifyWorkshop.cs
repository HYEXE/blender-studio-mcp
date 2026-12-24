using System;
using System.IO;
using System.Linq;
using System.Globalization;
using System.Collections.Generic;
using UnityEditor;
using UnityEngine;

public static class VerifyWorkshop {
    public static void Check(){
        var report = new List<string>{"scene,clipSeconds,meshes,frames,travel,rangeError"};
        int errors=0;
        foreach(string file in Directory.GetFiles("Assets", "*.fbx").OrderBy(f=>f)){
            try {
                var asset=AssetDatabase.LoadAssetAtPath<GameObject>(file);
                var clip=AssetDatabase.LoadAllAssetsAtPath(file).OfType<AnimationClip>().Where(c=>!c.name.StartsWith("__preview__")).OrderByDescending(c=>c.length).First();
                var model=UnityEngine.Object.Instantiate(asset);
                string id=Path.GetFileNameWithoutExtension(file);
                var marker = id.StartsWith("architecture-") ? "Door_L" :
                    id.StartsWith("product-") ? "BarTip" :
                    id.StartsWith("environment-") ? "Boat" : "Wrench";
                var tool=model.GetComponentsInChildren<Transform>(true).Single(t=>t.name==marker);
                var refs=File.ReadAllLines(Path.ChangeExtension(file,".txt")).Select(x=>float.Parse(x,CultureInfo.InvariantCulture)).ToArray();
                var renderers=model.GetComponentsInChildren<Renderer>(true).Length;
                float err=0, travel=0;
                Vector3 initial=Vector3.zero;
                for(int i=0;i<refs.Length;i++){
                    clip.SampleAnimation(model,i/24f);
                    if(i==0) initial=tool.position;
                    travel=Vector3.Distance(initial,tool.position);
                    err=Mathf.Max(err,Mathf.Abs(travel-refs[i]));
                }
                report.Add(FormattableString.Invariant($"{Path.GetFileNameWithoutExtension(file)},{clip.length:R},{renderers},{refs.Length},{travel:R},{err:R}"));
                if(clip.length<(refs.Length-1)/24f-.015f || renderers==0 || travel<0.59f || err>.03f) errors++;
                UnityEngine.Object.DestroyImmediate(model);
            } catch(Exception e) { Debug.LogError(file+" "+e.Message); errors++; }
        }
        File.WriteAllLines("verified.csv",report);
        if(errors>0 || report.Count<2) throw new Exception("Invalid import: "+errors);
        Debug.Log("WORKSHOP VERIFIED "+(report.Count-1));
    }
}
