/* A small local PDF 1.4 writer for Image QC. Coordinates are in points from
   the top left of a Letter page. Labels are encoded as data, never commands. */
'use strict';
const PdfWriter=(()=>{
  const height=792,encode=new TextEncoder();
  const ansi=new Map([...new TextDecoder('windows-1252').decode(
    Uint8Array.from({length:224},(_,i)=>i+32))].map((c,i)=>[c,i+32]));
  ansi.set('−',45);ansi.set('μ',181);
  // Standard Helvetica and Helvetica-Bold advance widths in thousandths
  // of an em, indexed from WinAnsi 32. Browser substitute fonts differ.
  const widths=[
    [
      278,278,355,556,556,889,667,191,333,333,389,584,278,333,278,278,
      556,556,556,556,556,556,556,556,556,556,278,278,584,584,584,556,
      1015,667,667,722,722,667,611,778,722,278,500,667,556,833,722,778,
      667,778,722,667,611,722,667,944,667,667,611,278,278,278,469,556,
      333,556,556,500,556,556,278,556,556,222,222,500,222,833,556,556,
      556,556,333,500,278,556,500,722,500,500,500,334,260,334,584,0,
      556,0,222,556,333,1000,556,556,333,1000,667,333,1000,0,611,0,
      0,222,222,333,333,350,556,1000,333,1000,500,333,944,0,500,667,
      278,333,556,556,556,556,260,556,333,737,370,556,584,333,737,333,
      400,584,333,333,333,556,537,278,333,333,365,556,834,834,834,611,
      667,667,667,667,667,667,1000,722,667,667,667,667,278,278,278,278,
      722,722,778,778,778,778,778,584,778,722,722,722,722,667,667,611,
      556,556,556,556,556,556,889,500,556,556,556,556,278,278,278,278,
      556,556,556,556,556,556,556,584,611,556,556,556,556,500,556,500
    ],[
      278,333,474,556,556,889,722,238,333,333,389,584,278,333,278,278,
      556,556,556,556,556,556,556,556,556,556,333,333,584,584,584,611,
      975,722,722,722,722,667,611,778,722,278,556,722,611,833,722,778,
      667,778,722,667,611,722,667,944,667,667,611,333,278,333,584,556,
      333,556,611,556,611,556,333,611,611,278,278,556,278,889,611,611,
      611,611,389,556,333,611,556,778,556,556,500,389,280,389,584,0,
      556,0,278,556,500,1000,556,556,333,1000,667,333,1000,0,611,0,
      0,278,278,500,500,350,556,1000,333,1000,556,333,944,0,500,667,
      278,333,556,556,556,556,280,556,333,737,370,556,584,333,737,333,
      400,584,333,333,333,611,556,278,333,333,365,556,834,834,834,611,
      722,722,722,722,722,722,1000,722,667,667,667,667,278,278,278,278,
      722,722,778,778,778,778,778,584,778,722,722,722,722,667,667,611,
      556,556,556,556,556,556,889,556,556,556,556,556,278,278,278,278,
      611,611,611,611,611,611,611,584,611,611,611,611,611,556,611,556
    ]
  ];
  function pt(n){
    if(!Number.isFinite(n)||Math.abs(n)>1e8)throw Error('Invalid PDF coordinate.');
    return String(+n.toFixed(4))
  }
  function color(hex){
    if(!/^#([0-9a-f]{3}|[0-9a-f]{6})$/i.test(hex))throw Error('Invalid PDF color.');
    if(hex.length===4)hex=hex.replace(/[0-9a-f]/gi,c=>c+c);
    return hex.slice(1).match(/../g).map(h=>pt(parseInt(h,16)/255)).join(' ')+' rg'
  }
  function stream(bytes,fields){
    return new Blob(['<< '+fields+' /Length '+bytes.length+' >>\nstream\n',bytes,'\nendstream'])
  }
  async function compressed(bytes,fields=''){
    const data=new Blob([bytes]).stream().pipeThrough(new CompressionStream('deflate'));
    return stream(new Uint8Array(await new Response(data).arrayBuffer()),fields+' /Filter /FlateDecode')
  }
  function create(){
    const parts=[null,'<< /Type /Catalog /Pages 2 0 R >>',null],pages=[];
    const add=object=>parts.push(object)-1;
    const fonts=['Helvetica','Helvetica-Bold'].map((name,i)=>
      '/F'+i+' '+add('<< /Type /Font /Subtype /Type1 /BaseFont /'+name+' /Encoding /WinAnsiEncoding >>')+' 0 R').join(' ');
    const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d',{willReadFrequently:true});
    const font=bold=>(bold?'bold ':'')+'64px Arial, sans-serif';
    function measure(input,size,bold){
      const label=String(input).normalize('NFC').replace(/[\x00-\x1F\x7F-\x9F]/g,' ');
      const codes=Array.from(label,c=>ansi.get(c));
      if(codes.includes(undefined)){
        ctx.font=font(bold);
        return {label,advance:ctx.measureText(label).width*size/64}
      }
      return {codes,advance:codes.reduce((sum,c)=>sum+widths[+!!bold][c-32],0)*size/1000}
    }
    function page(){
      const ops=[],images=[];
      pages.push({ops,images});
      function place(id,x,y,w,h){
        images.push('/I'+id+' '+id+' 0 R');
        ops.push('q '+[w,0,0,h,x,height-y-h].map(pt).join(' ')+' cm /I'+id+' Do Q')
      }
      function rect(x,y,w,h,hex){
        ops.push(color(hex)+' '+[x,height-y-h,w,h].map(pt).join(' ')+' re f')
      }
      function text(input,x,y,size,hex,{bold=false,align='left',maxWidth=Infinity}={}){
        const {label,codes,advance}=measure(input,size,bold);
        const w=Math.min(advance,maxWidth);
        if(w<=0)return;
        if(align==='right')x-=w;
        if(align==='center')x-=w/2;
        ops.push(color(hex));
        if(codes){
          const bytes=codes.map(c=>c.toString(16).padStart(2,'0')).join('');
          ops.push('BT /F'+(+!!bold)+' '+pt(size)+' Tf '+pt(w/advance*100)+' Tz '+
            pt(x)+' '+pt(height-y)+' Td <'+bytes+'> Tj ET');
          return
        }
        // Non-Western labels use the browser's installed fonts. A transparent
        // stencil preserves the fill color on both white and shaded cells.
        const cols=Math.min(4096,Math.ceil(advance*64/size)+8),rows=104,stride=Math.ceil(cols/8);
        canvas.width=cols;canvas.height=rows;ctx.font=font(bold);
        ctx.fillText(label,4,76,cols-8);
        const rgba=ctx.getImageData(0,0,cols,rows).data,mask=new Uint8Array(stride*rows).fill(255);
        for(let j=0;j<rows;j++)for(let i=0;i<cols;i++)
          if(rgba[4*(j*cols+i)+3]>=128)mask[j*stride+(i>>3)]&=~(128>>(i%8));
        const id=add(stream(mask,'/Type /XObject /Subtype /Image /ImageMask true /BitsPerComponent 1 /Width '+cols+' /Height '+rows));
        const actual=label.split('').map(c=>c.charCodeAt(0).toString(16).padStart(4,'0')).join('');
        ops.push('/Span << /ActualText <FEFF'+actual+'> >> BDC');
        // Give PDF readers a selectable text span matching the stencil. Some
        // readers ignore ActualText on an image without a text operator.
        ops.push('q BT /F0 '+pt(size)+' Tf '+pt(100*w/(size*.278))+' Tz 3 Tr '+
          pt(x)+' '+pt(height-y)+' Td <20> Tj ET Q');
        const unit=w/(cols-8);
        place(id,x-4*unit,y-76*size/64,cols*unit,rows*size/64);
        ops.push('EMC')
      }
      async function gray(url,x,y,w,h){
        if(!url.startsWith('data:image/png;base64,'))throw Error('Invalid PDF thumbnail.');
        const image=new Image();image.src=url;await image.decode();
        const cols=image.naturalWidth,rows=image.naturalHeight;
        canvas.width=cols;canvas.height=rows;
        ctx.fillStyle='#000';ctx.fillRect(0,0,cols,rows);ctx.drawImage(image,0,0);
        const rgba=ctx.getImageData(0,0,cols,rows).data,pixels=new Uint8Array(cols*rows);
        for(let i=0;i<pixels.length;i++)pixels[i]=rgba[i*4];
        const fields='/Type /XObject /Subtype /Image /BitsPerComponent 8 /ColorSpace /DeviceGray /Width '+cols+' /Height '+rows;
        const id=add(await compressed(pixels,fields)),scale=Math.min(w/cols,h/rows);
        place(id,x+(w-cols*scale)/2,y+(h-rows*scale)/2,cols*scale,rows*scale)
      }
      return {rect,text,gray,width:(s,size,bold=false)=>measure(s,size,bold).advance}
    }
    async function finish(){
      if(!pages.length)throw Error('Cannot export an empty PDF.');
      const kids=[];
      for(const {ops,images} of pages){
        const content=add(await compressed(encode.encode(ops.join('\n'))));
        const resources='/Font << '+fonts+' >> /XObject << '+images.join(' ')+' >>';
        kids.push(add('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << '+
          resources+' >> /Contents '+content+' 0 R >>')+' 0 R')
      }
      parts[2]='<< /Type /Pages /Kids ['+kids.join(' ')+'] /Count '+kids.length+' >>';
      const result=[new Blob(['%PDF-1.4\n%âãÏÓ\n'])];
      let offset=result[0].size,xref='xref\n0 '+parts.length+'\n0000000000 65535 f\r\n';
      // Cross-reference offsets are byte positions, including binary streams.
      for(let id=1;id<parts.length;id++){
        const object=new Blob([id+' 0 obj\n',parts[id],'\nendobj\n']);
        result.push(object);
        xref+=String(offset).padStart(10,'0')+' 00000 n\r\n';
        offset+=object.size
      }
      result.push(xref+'trailer\n<< /Size '+parts.length+' /Root 1 0 R >>\nstartxref\n'+offset+'\n%%EOF\n');
      return new Blob(result,{type:'application/pdf'})
    }
    return {page,finish}
  }
  return {create}
})();
