using System.Windows;
using Chimera.Core.Exports;

namespace Chimera.App;

public partial class App : Application
{
    protected override void OnStartup(StartupEventArgs e)
    {
        if (e.Args is ["join", .. var join]) Environment.Exit(JoinCommand.Run(join));       // the export scripts want no window
        base.OnStartup(e);
        DispatcherUnhandledException += (_, problem) =>
        {
            // Better to say it and go on than to lose someone's hybrid.
            MessageBox.Show(problem.Exception.Message, "Chimera ran into a problem", MessageBoxButton.OK, MessageBoxImage.Warning);
            problem.Handled = true;
        };
        new MainWindow().Show();
    }
}
