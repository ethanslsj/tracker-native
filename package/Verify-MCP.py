"""Exercise the portable runtime through the public MCP stdio entry point."""
import asyncio
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main(output):
    demo = Path(sys.executable).resolve().parents[2] / 'demo'
    parameters = StdioServerParameters(command=sys.executable, args=['-m', 'tracker_mcp.server'],
        env={'TRACKER_MCP_ALLOWED_ROOTS': os.pathsep.join([str(demo), str(output)]), 'PYTHONUTF8': '1'})
    async with stdio_client(parameters) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = {tool.name for tool in tools.tools}
            if not {'inspect_video', 'get_tracker_live_state', 'list_tracker_roots', 'track_video_rotor'}.issubset(names):
                raise RuntimeError('Expected portable MCP tools were missing.')
            print('PASS portable stdio MCP initialized, tools=' + str(len(names)))

            async def call(name, **arguments):
                response = await session.call_tool(name, arguments)
                if response.isError:
                    raise RuntimeError(str(response.content))
                return json.loads(response.content[0].text)

            video = str(demo / 'synthetic-motion.avi')
            csv = str(output / 'points.csv')
            project = str(output / 'result.trk')
            assert str(demo) in (await call('list_tracker_roots'))['roots']
            info = await call('inspect_video', path=video)
            assert info['frame_count'] == 40
            result = await call('track_video_adaptive', path=video, start_frame=0, end_frame=39,
                                anchors=[dict(track='ball', frame=0, x_px=75, y_px=395)], output_csv=csv)
            assert result['quality_counts'].get('tracked', 0) >= 37
            fit = await call('analyze_tracker_csv', csv_path=csv, track_name='ball', draws=100,
                             summary_only=True, start_frame=0, end_frame=39)
            assert fit['sample_count'] >= 38 and 'frames' not in fit
            await call('export_tracker_trk', video_path=video, csv_path=csv, output_trk=project)
            saved = await call('inspect_tracker_project', path=project)
            assert saved['tracks'][0]['stored_pixel_marks'] == fit['sample_count']
            print('PASS demo video -> tracking -> CSV -> analysis -> Tracker project round trip')


with TemporaryDirectory() as folder:
    asyncio.run(main(Path(folder)))
