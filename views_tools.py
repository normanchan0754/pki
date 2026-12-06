from django.shortcuts import render
from django.http import HttpResponse,JsonResponse
from django.views.decorators.csrf import csrf_protect,csrf_exempt
import os
import tempfile
# from io import BytesIO
from .pdflabel2dxf import process_pdf

# import ezdxf
# import matplotlib.pyplot as plt
# from ezdxf.addons.drawing import RenderContext, Frontend
# from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

def pdflabel2dxf_index(request):
    return render(request, 'gen_labeldxf.html')

@csrf_protect
def pdflabel2dxf_view(request):
    if request.method == 'POST' and request.FILES.get('pdf_file'):
        pdf_file = request.FILES['pdf_file']
        tolerance = int(request.POST.get('tolerance', 20))

        # Create temporary files
        with tempfile.NamedTemporaryFile(delete=False, suffix='.pdf') as temp_pdf:
            for chunk in pdf_file.chunks():
                temp_pdf.write(chunk)
            temp_pdf_path = temp_pdf.name

        temp_dxf_path = tempfile.mktemp(suffix='.dxf')

        try:
            # Process PDF to DXF
            process_pdf(temp_pdf_path, temp_dxf_path, tolerance)

            # Read DXF file and return as response
            with open(temp_dxf_path, 'rb') as dxf_file:
                response = HttpResponse(dxf_file.read(), content_type='application/dxf')
                response['Content-Disposition'] = 'attachment; filename="output.dxf"'
                return response
        finally:
            # Clean up temporary files
            # if os.path.exists(temp_pdf_path):
            #     os.remove(temp_pdf_path)
            if os.path.exists(temp_dxf_path):
                os.remove(temp_dxf_path)

    return HttpResponse(status=400)


@csrf_exempt
def pdflabel2dxf_view1(request):
    if request.method == 'POST' and request.FILES.get('pdf_file'):
        pdf_file = request.FILES['pdf_file']
        tolerance = int(request.POST.get('tolerance', 50))

        # Create temporary files
        with tempfile.NamedTemporaryFile(delete=False, suffix='.pdf') as temp_pdf:
            for chunk in pdf_file.chunks():
                temp_pdf.write(chunk)
            temp_pdf_path = temp_pdf.name

        temp_dxf_path = tempfile.mktemp(suffix='.dxf')

        try:
            # Process PDF to DXF
            process_pdf(temp_pdf_path, temp_dxf_path, tolerance)
            # Use ezdxf to load DXF
            # Read DXF file content
            with open(temp_dxf_path, 'rb') as f:
                dxf_content = f.read()

            # Use ezdxf to load DXF from BytesIO
            doc = ezdxf.read(BytesIO(dxf_content))  # Use read() instead of readfile()

            # Convert to SVG using ezdxf's SVG export (requires ezdxf 1.0.0+)
            # Create a matplotlib figure
            fig, ax = plt.subplots()
            ctx = RenderContext(doc)
            out = MatplotlibBackend(ax)
            Frontend(ctx, out).draw_layout(doc.modelspace(), finalize=True)

            # Save to SVG
            svg_buffer = BytesIO()
            fig.savefig(svg_buffer, format='svg')
            plt.close(fig)  # Close the figure to free memory
            svg_content = svg_buffer.getvalue().decode('utf-8')

            # Return both DXF for download and SVG for preview
            response = HttpResponse(content_type='application/dxf')
            response['Content-Disposition'] = 'attachment; filename="output.dxf"'
            response.write(dxf_content)
            # Save SVG content to a temporary file or return as JSON
            import base64
            svg_base64 = base64.b64encode(svg_content.encode('utf-8')).decode('utf-8')
            response['X-SVG-Content'] = svg_base64  # Custom header for SVG data
            return response
        # except ezdxf.DXFStructureError as e:
        #     return HttpResponse(f"Error processing DXF: {str(e)}", status=400)
        # except FileNotFoundError as e:
        #     return HttpResponse(f"DXF file not found: {str(e)}", status=400)
        # except Exception as e:
        #     return HttpResponse(f"Unexpected error: {str(e)}", status=500)
        finally:
            # Clean up temporary files
            # if os.path.exists(temp_pdf_path):
            #     os.remove(temp_pdf_path)
            if os.path.exists(temp_dxf_path):
                os.remove(temp_dxf_path)

    return HttpResponse(status=400)