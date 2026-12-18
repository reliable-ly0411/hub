// Runs only on fresh synthetic records. Does not call CoreManager, system proxy or TUN.
using System.Text.Json;
using ServiceLib.Manager;
using ServiceLib.Handler;
using ServiceLib.Handler.Builder;
using ServiceLib.Models.Entities;
using ServiceLib.Common;
using ServiceLib.Enums;

void Check(bool ok, string description)
{
    if (!ok) { Console.Error.WriteLine("FAIL " + description); Environment.Exit(1); }
    Console.WriteLine("PASS " + description);
}
string seed = Path.Combine(AppContext.BaseDirectory, "synthetic-" + Guid.NewGuid().ToString("N"));
Directory.CreateDirectory(Path.Combine(seed,"bin"));
string configDir = Directory.CreateDirectory(Path.Combine(seed,"guiConfigs")).FullName;
File.WriteAllText(Path.Combine(configDir,"guiNConfig.json"), "{}");
File.WriteAllBytes(Path.Combine(configDir,"guiNDB.db"), []);
string token = Guid.NewGuid().ToString("N");
Environment.SetEnvironmentVariable("NODESCOPE_DATA",seed);
Environment.SetEnvironmentVariable("NODESCOPE_LINK",token);
Check(NodeScopeLink.Pair() && Utils.StartupPath() == seed && Environment.GetEnvironmentVariable("NODESCOPE_LINK")==null, "isolated path");
Check(AppManager.Instance.InitApp(), "native SQLite initialization");
var config = AppManager.Instance.Config;
config.TunModeItem.EnableTun = false;
config.Inbound.First().LocalPort = 49321;
await ProfileExManager.Instance.Init();
foreach (var id in new [] { "101","102","103" })
{
    var node = new ProfileItem { ConfigType=EConfigType.Trojan, CoreType=ECoreType.Xray, IndexId=id,
        Network="tcp", Port=443, StreamSecurity="tls", Address="dummy" + id + ".invalid", Password="sample", Remarks="demo-"+id, IsSub=false };
    await ConfigHandler.AddServerCommon(config, node);
}
config.IndexId = "101";
await ConfigHandler.SaveConfig(config);
var outDir = Path.GetDirectoryName(typeof(Program).Assembly.Location)!;
int callbacks = 0;
async Task<bool> SubstituteReload(bool pre)
{
    callbacks++;
    var profile = await AppManager.Instance.GetProfileItem(config.IndexId);
    var plan = await CoreConfigContextBuilder.BuildAll(config, profile!);
    if (!plan.Success || pre) return false;
    var rc = await CoreConfigHandler.GenerateClientConfig(plan.MainResult.Context,null);
    if (rc.Success != true || rc.Data == null) return false;
    if (profile!.ConfigType==EConfigType.PolicyGroup)
    {
        string text=rc.Data.ToString()!;
        var routing=JsonDocument.Parse(text).RootElement.GetProperty("routing");
        var balancers=routing.GetProperty("balancers");
        var mode=profile.GetProtocolExtra().MultipleLoad;
        var count=balancers.GetArrayLength();
        var strategy=balancers[0].GetProperty("strategy").GetProperty("type").GetString();
        File.WriteAllText(Path.Combine(outDir, $"{mode}.json"), text);
        Console.WriteLine($"Generated {mode} => {strategy} balancers={count}");
        if (count<1 || !text.Contains("dummy102.invalid") || !text.Contains("dummy103.invalid") ||
            text.Contains("dummy101.invalid")) return false;
    }
    return true;
}
Task<NodeScopeLink.Reply> Exec(NodeScopeLink.Request req) => NodeScopeLink.Execute(config,req,()=>true,SubstituteReload);
if (args.Contains("--pipe"))
{
    Console.WriteLine($"READY {token} {Environment.ProcessId}");
    using var cancel = new CancellationTokenSource(TimeSpan.FromSeconds(45));
    await NodeScopeLink.Listen(token,async req =>
    {
        var reply = await Exec(req);
        if (req.op=="activate" && req.ids.FirstOrDefault()=="101") cancel.CancelAfter(350);
        return reply;
    },cancel.Token);
    return;
}
Check(!(await Exec(new("activate","102",["103"],""))).ok,"stale active refused");
Check(!(await Exec(new("balance","101",["102","102"],"Random"))).ok,"duplicates refused");
Check(!(await Exec(new("balance","101",["102","999"],"Random"))).ok,"missing member refused");
Check(!(await Exec(new("balance","101",["102","103"],"unsupported"))).ok && callbacks==0,"invalid strategy refused");
var result = await Exec(new("activate","101",["102"],""));
Check(result.ok && config.IndexId=="102" && result.previous=="101", "activation with native config save");
foreach (var mode in new[]{"RoundRobin","Random","LeastPing"})
{
    result = await Exec(new("balance",config.IndexId,["102","103"],mode));
    if (!result.ok) Console.WriteLine(result.message);
    Check(result.ok && config.IndexId==result.active, "create " + mode);
    string group = result.active;
    int before = callbacks;
    result = await Exec(new("balance",config.IndexId,["102","103"],mode));
    Check(result.ok && result.active==group && before==callbacks, "reuse " + mode);
    Check(!(await Exec(new("balance",group,["102",group],mode))).ok, "no nested policies");
    Check((await Exec(new("activate",group,["102"],""))).ok, "restore active");
}
var failure = await NodeScopeLink.Execute(config,new("activate","102",["103"],""),()=>true,
    pre => Task.FromResult(config.IndexId=="102"));
Check(!failure.ok && config.IndexId=="102" && ConfigHandler.LoadConfig()!.IndexId=="102" && failure.message.Contains("已恢复"),"failure rollback persisted");
Check((await AppManager.Instance.ProfileItems(""))?.Count==6,"exactly three new native groups");
// Only generate the app's data structures. No core or network adapter is started.
await ConfigHandler.InitBuiltinRouting(config);
await ConfigHandler.InitBuiltinDNS(config);
await ConfigHandler.InitBuiltinFullConfigTemplate(config);
config.TunModeItem.EnableTun=true;
var policy=(await AppManager.Instance.ProfileItems(""))!.First(x=>x.ConfigType==EConfigType.PolicyGroup);
var plan=await CoreConfigContextBuilder.BuildAll(config,policy);
Check(plan.Success && plan.PreSocksResult!=null, "synthetic TUN has separate pre-socks context");
var preConfig=await CoreConfigHandler.GenerateClientConfig(plan.PreSocksResult!.Context,null);
Check(preConfig.Success==true, "synthetic TUN config generated in memory");
config.TunModeItem.EnableTun=false;
