// The browser never supplies a filesystem path. Only this native picker writes
// one to the parent process, over an inherited pipe, after a user selection.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal sealed class AtlasWindow : Form
{
    static bool english = System.Globalization.CultureInfo.CurrentUICulture.TwoLetterISOLanguageName != "ru";
    static string UI(string ru, string en) { return english ? en : ru; }

    static string origin, profile, session;
    static StreamReader input;
    static StreamWriter output;
    static AtlasWindow home;
    readonly WebView2 browser = new WebView2();
    readonly string address;

    [STAThread]
    static int Main(string[] args)
    {
        if (args.Length != 2) return 1;
        origin = "http://127.0.0.1:" + int.Parse(args[0]);
        profile = args[1];
        input = new StreamReader(Console.OpenStandardInput(), Encoding.UTF8);
        output = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)) { AutoFlush = true };
        session = input.ReadLine();
        if (String.IsNullOrEmpty(session)) return 1;
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        home = new AtlasWindow(origin + "/");
        Application.Run(home);
        return Environment.ExitCode;
    }

    AtlasWindow(string url)
    {
        address = url;
        Text = "Build Atlas · PoE 2";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition = FormStartPosition.CenterScreen;
        AutoScaleMode = AutoScaleMode.Dpi;
        var area = Screen.FromPoint(Cursor.Position).WorkingArea;
        Size = new Size(Math.Min(1390, area.Width - 48), Math.Min(930, area.Height - 36));
        MinimumSize = new Size(640, 480);
        BackColor = Color.FromArgb(14, 17, 22);
        browser.DefaultBackgroundColor = BackColor;
        browser.Dock = DockStyle.Fill;
        Controls.Add(browser);
        Shown += Start;
    }

    static bool IsLocal(string url)
    {
        return url.StartsWith(origin + "/", StringComparison.Ordinal);
    }

    async void Start(object sender, EventArgs args)
    {
        try
        {
            var env = await CoreWebView2Environment.CreateAsync(null, profile);
            if (IsDisposed) return;
            await browser.EnsureCoreWebView2Async(env);
            var view = browser.CoreWebView2;
            view.Settings.AreDevToolsEnabled = false;
            view.Settings.AreHostObjectsAllowed = false;
            view.Settings.IsStatusBarEnabled = false;
            view.Settings.IsPasswordAutosaveEnabled = false;
            view.Settings.IsGeneralAutofillEnabled = false;
            view.NavigationStarting += (s, e) => {
                if (!IsLocal(e.Uri)) e.Cancel = true;
                // Opening a card from the map should keep the main window's drafts.
                if (this != home && e.Uri.StartsWith(origin + "/#", StringComparison.Ordinal)) {
                    e.Cancel = true;
                    home.browser.CoreWebView2.Navigate(e.Uri);
                    if (home.WindowState == FormWindowState.Minimized) home.WindowState = FormWindowState.Normal;
                    home.Activate();
                }
            };
            view.NewWindowRequested += (s, e) => {
                e.Handled = true;
                if (!e.IsUserInitiated) return;
                Uri url;
                if (!Uri.TryCreate(e.Uri, UriKind.Absolute, out url)) return;
                if (IsLocal(e.Uri) && url.AbsolutePath == "/map")
                    new AtlasWindow(e.Uri).Show(home);
                else if (url.Scheme == "https") {
                    try { Process.Start(new ProcessStartInfo(url.AbsoluteUri) { UseShellExecute = true }); }
                    catch (System.ComponentModel.Win32Exception) {
                        MessageBox.Show(this, UI("Не удалось открыть ссылку в браузере.", "Could not open the link in your browser."), Text);
                    }
                }
            };
            view.AddWebResourceRequestedFilter(origin + "/*", CoreWebView2WebResourceContext.All);
            view.WebResourceRequested += (s, e) => {
                if (IsLocal(e.Request.Uri)) e.Request.Headers.SetHeader("X-Atlas-Desktop", session);
            };
            view.DocumentTitleChanged += (s, e) => Text = view.DocumentTitle;
            if (this == home) {
                view.WebMessageReceived += Message;
                await view.AddScriptToExecuteOnDocumentCreatedAsync("window.buildAtlasDesktop = true");
                ReadReplies();
            }
            view.Navigate(address);
        }
        catch (Exception) {
            if (IsDisposed) return;
            if (this == home) Environment.ExitCode = 1;
            else MessageBox.Show(this, UI("Не удалось открыть карту.", "Could not open the map."), Text);
            Close();
        }
    }

    async void ReadReplies()
    {
        try {
            string json;
            while ((json = await input.ReadLineAsync()) != null) {
                if (IsDisposed) return;
                browser.CoreWebView2.PostWebMessageAsJson(json);
            }
        } catch (IOException) { }
        if (!IsDisposed) Close();
    }

    void Message(object sender, CoreWebView2WebMessageReceivedEventArgs e)
    {
        if (!IsLocal(e.Source)) return;
        string command;
        try { command = e.TryGetWebMessageAsString(); }
        catch (ArgumentException) { return; }
        if (command == "language-en" || command == "language-ru") {
            english = command == "language-en";
            return;
        }
        // Open modal dialogs after the WebView2 callback has returned.
        BeginInvoke((Action)(() => {
            try { Choose(command); }
            catch (Exception ex) {
                if (!(ex is COMException || ex is System.ComponentModel.Win32Exception ||
                      ex is InvalidOperationException)) throw;
                MessageBox.Show(this, UI("Не удалось открыть окно выбора. Попробуй ещё раз.", "Could not open the file picker. Try again."), Text);
                Choose("paths");
            }
        }));
    }

    void Choose(string command)
    {
        string selected = "";
        switch (command) {
            case "pick-log":
                using (var dialog = new OpenFileDialog {
                    Title = UI("Журнал Path of Exile 2", "Path of Exile 2 log"),
                    Filter = UI("Журнал игры|Client.txt", "Game log|Client.txt"),
                    CheckFileExists = true, RestoreDirectory = true, DereferenceLinks = false
                }) {
                    if (dialog.ShowDialog(this) == DialogResult.OK) selected = dialog.FileName;
                }
                break;
            case "pick-builds":
                selected = FolderPicker.Show(Handle, UI("Папка с XML-сборками Path of Building 2", "Path of Building 2 XML builds folder"));
                break;
            case "paths":
            case "auto-log":
            case "auto-builds":
                break;
            default:
                return;
        }
        try { output.WriteLine(command + "\t" + selected); }
        catch (IOException) { Close(); }
    }
}

// .NET Framework's FolderBrowserDialog requires a Desktop shell folder and
// has no address bar. Use the same Windows file dialog as the log picker.
internal static class FolderPicker
{
    [ComImport, Guid("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7")]
    class FileOpenDialog {}

    // IFileDialog through GetResult. Unused slots preserve the COM vtable order.
    [ComImport, Guid("42F85136-DB7E-439C-85F1-E4075D135FC8"),
     InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IFileDialog
    {
        [PreserveSig] int Show(IntPtr parent);
        void SetFileTypes();
        void SetFileTypeIndex();
        void GetFileTypeIndex();
        void Advise();
        void Unadvise();
        void SetOptions(uint flags);
        void GetOptions(out uint flags);
        void SetDefaultFolder();
        void SetFolder();
        void GetFolder();
        void GetCurrentSelection();
        void SetFileName();
        void GetFileName();
        void SetTitle([MarshalAs(UnmanagedType.LPWStr)] string title);
        void SetOkButtonLabel();
        void SetFileNameLabel();
        void GetResult(out IShellItem item);
    }

    [ComImport, Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE"),
     InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IShellItem
    {
        void BindToHandler();
        void GetParent();
        void GetDisplayName(uint format, [MarshalAs(UnmanagedType.LPWStr)] out string name);
    }

    public static string Show(IntPtr owner, string title)
    {
        var dialog = (IFileDialog)new FileOpenDialog();
        IShellItem item = null;
        try {
            uint flags;
            dialog.GetOptions(out flags);
            dialog.SetOptions(flags | 0x20 | 0x40); // FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM
            dialog.SetTitle(title);
            int result = dialog.Show(owner);
            if (result == unchecked((int)0x800704C7)) return ""; // cancelled
            Marshal.ThrowExceptionForHR(result);
            dialog.GetResult(out item);
            string path;
            item.GetDisplayName(0x80058000, out path); // SIGDN_FILESYSPATH
            return path;
        } finally {
            if (item != null) Marshal.ReleaseComObject(item);
            Marshal.ReleaseComObject(dialog);
        }
    }
}
