using System.Threading.Channels;
using Raah.Application.Runs;

namespace Raah.Infrastructure.Runs;

/// <summary>In-process queue between the API and the run worker (single API instance in the MVP).
/// Runs lost on restart are marked Failed by the worker at startup, so no run stays "running" forever.</summary>
internal sealed class ChannelRunQueue : IRunQueue
{
    private readonly Channel<Guid> _channel = Channel.CreateBounded<Guid>(new BoundedChannelOptions(100)
    {
        SingleReader = true,
        FullMode = BoundedChannelFullMode.Wait,
    });

    public ValueTask EnqueueAsync(Guid runId, CancellationToken cancellationToken) => _channel.Writer.WriteAsync(runId, cancellationToken);

    public IAsyncEnumerable<Guid> ReadAllAsync(CancellationToken cancellationToken) => _channel.Reader.ReadAllAsync(cancellationToken);
}
