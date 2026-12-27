using System.Windows.Threading;

namespace Chimera.Core.Tests;

/// <summary>Runs a test the way the program runs: on one thread, with a queue for what is finished later.</summary>
static class WindowThread
{
    public static Task Run(Func<Task> test)
    {
        var done = new TaskCompletionSource();
        var thread = new Thread(() =>
        {
            SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext());
            Dispatcher.CurrentDispatcher.InvokeAsync(async () =>
            {
                try
                {
                    await test();
                    done.SetResult();
                }
                catch (Exception e)
                {
                    done.SetException(e);
                }
                Dispatcher.CurrentDispatcher.BeginInvokeShutdown(DispatcherPriority.Background);
            });
            Dispatcher.Run();
        });
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        return done.Task;
    }
}
