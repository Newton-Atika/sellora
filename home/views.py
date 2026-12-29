from django.shortcuts import render
from django.template.loader import render_to_string
from django.http import HttpResponse

def index(request):
    return render(request, "home/index.html")


def privacy_policy(request):
    return render(request, "home/privacy_policy.html")


def terms_of_use(request):
    return render(request, "home/terms_of_use.html")

def demo(request):
    return render(request, "home/demo.html")

def sitemap(request):
    xml = render_to_string(
        "home/sitemap.xml",
        {"domain": "https://www.uzaora.com"}
    )
    return HttpResponse(xml, content_type="application/xml")
